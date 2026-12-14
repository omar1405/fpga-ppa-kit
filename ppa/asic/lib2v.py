#!/usr/bin/env python3
"""Write Verilog simulation models for the cells of a Liberty library.

    python ppa/asic/lib2v.py sky130_fd_sc_hd__tt_025C_1v80.lib cells.v

The models come from the `function`, `ff` and `latch` entries, so a routed
netlist can be simulated without the vendor's own models. Every timing arc gets
a `specify` path with zero delay, which an SDF file then fills in. There are no
setup or hold checks: static timing analysis covers those.
"""
from __future__ import annotations

import pathlib
import re
import sys

COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
TOKEN = re.compile(r'''
    (?P<group>\w+)\s*\((?P<name>[^(){};]*)\)\s*\{          # kind (name) {
  | (?P<key>\w+)\s*:\s*(?P<value>"[^"]*"|[^;{}"]*?)\s*(?:;|\n|(?=\}))   # key : value ;
  | \w+\s*\((?:"[^"]*"|[^"()])*\)\s*;?                   # table ("...");
  | (?P<close>\})
''', re.VERBOSE)


class Group:
    def __init__(self, kind: str, name: str):
        self.kind, self.name = kind, name.replace('"', "").strip()
        self.attrs: dict[str, str] = {}
        self.groups: list[Group] = []

    def all(self, kind: str) -> list["Group"]:
        return [g for g in self.groups if g.kind == kind]


def read_liberty(path) -> Group:
    """Parse the group structure. Numeric tables are skipped."""
    root = Group("file", "")
    stack = [root]
    text = COMMENT.sub("", pathlib.Path(path).read_text(encoding="utf-8", errors="replace"))
    for token in TOKEN.finditer(text):
        if token["group"]:
            new = Group(token["group"], token["name"])
            stack[-1].groups.append(new)
            stack.append(new)
        elif token["key"]:
            stack[-1].attrs[token["key"]] = token["value"].strip('" ')
        elif token["close"]:
            if len(stack) == 1:
                raise ValueError(f"{path}: unbalanced braces")
            stack.pop()
    if len(stack) != 1:
        raise ValueError(f"{path}: {len(stack) - 1} groups are not closed")
    return root


def expression(text: str) -> str:
    """Liberty boolean expression to Verilog."""
    text = re.sub(r"(\w+)\s*'", r"!\1", text)
    text = re.sub(r"(?<=[\w)])\s+(?=[\w(!])", " & ", text)
    return text.replace("*", "&").replace("+", "|").replace("!", "~")


def edge(text: str) -> str:
    """Clock expression ("CLK", "!CLK_N") to an event."""
    text = text.replace("(", "").replace(")", "").strip()
    return f"negedge {text[1:].strip()}" if text.startswith("!") else f"posedge {text}"


def cell_model(cell: Group) -> str | None:
    """Verilog of one cell, or None for a cell with no logic to model."""
    pins = [p for p in cell.all("pin") if p.attrs.get("direction") in ("input", "output")]
    inputs = [p.name for p in pins if p.attrs["direction"] == "input"]
    outputs = [p for p in pins if p.attrs["direction"] == "output"]
    if not outputs:
        return f"module {cell.name} ({', '.join(inputs)});\n" + \
               "".join(f"  input {i};\n" for i in inputs) + "endmodule\n"
    body, states = [], {}
    storage = cell.all("ff") + cell.all("latch")
    gate = "clock_gating_integrated_cell" in cell.attrs
    if gate:
        # A latch that is open while the clock is low, then an AND gate.
        clock = next(p.name for p in pins if p.attrs.get("clock_gate_clock_pin") == "true")
        enables = [p.name for p in pins
                   if "true" in (p.attrs.get("clock_gate_enable_pin"), p.attrs.get("clock_gate_test_pin"))]
        body += ["  reg held;", f"  always @* if (!{clock}) held = {' | '.join(enables)};"]
        states = {outputs[0].name: f"{clock} & held"}
    for group in storage:
        q, qn = [n.strip() for n in group.name.split(",")][:2]
        attrs = {k: expression(v) for k, v in group.attrs.items()}
        clear, preset = attrs.get("clear"), attrs.get("preset")
        resets = [(clear, "1'b0")] if clear else []
        resets += [(preset, "1'b1")] if preset else []
        body += [f"  reg {q};", f"  wire {qn} = ~{q};"]
        for number, (condition, _) in enumerate(resets):
            body.append(f"  wire async{number} = {condition};")
        lead = "".join(f"if (async{n}) {q} {{op}} {value}; else " for n, (_, value) in enumerate(resets))
        if group.kind == "ff":
            events = [edge(group.attrs["clocked_on"])] + [f"posedge async{n}" for n in range(len(resets))]
            body.append(f"  always @({' or '.join(events)}) {lead.replace('{op}', '<=')}"
                        f"{q} <= {attrs['next_state']};")
        else:
            body.append(f"  always @* {lead.replace('{op}', '=')}"
                        f"if ({attrs['enable']}) {q} = {attrs['data_in']};")
    paths = []
    for pin in outputs:
        value = states.get(pin.name)
        if value is None:
            if "function" not in pin.attrs:
                return None
            value = expression(pin.attrs["function"])
        body.append(f"  assign {pin.name} = {value};")
        related = []
        for arc in pin.all("timing"):
            if "tri" in arc.attrs.get("timing_type", "") or "three" in arc.attrs.get("timing_type", ""):
                continue
            for source in arc.attrs.get("related_pin", "").split():
                if source in inputs and source not in related:
                    related.append(source)
        paths += [f"    ({source} => {pin.name}) = 0;" for source in related]
    ports = inputs + [p.name for p in outputs]
    text = [f"module {cell.name} ({', '.join(ports)});"]
    text += [f"  input {name};" for name in inputs] + [f"  output {p.name};" for p in outputs]
    text += body
    if paths:
        text += ["  specify"] + paths + ["  endspecify"]
    return "\n".join(text + ["endmodule"]) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    library = read_liberty(argv[1]).groups[0]
    models, skipped = [], []
    for cell in library.all("cell"):
        model = cell_model(cell)
        if model is None:
            skipped.append(cell.name)
        else:
            models.append(model)
    text = "`timescale 1ns / 1ps\n`celldefine\n" + "\n".join(models) + "`endcelldefine\n"
    pathlib.Path(argv[2]).write_text(text, encoding="utf-8", newline="\n")
    print(f"{argv[2]}: {len(models)} cells" + (f", skipped {' '.join(skipped)}" if skipped else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
