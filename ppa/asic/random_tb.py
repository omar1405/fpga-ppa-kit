#!/usr/bin/env python3
"""Write a testbench that drives a routed netlist with random inputs.

    python ppa/asic/random_tb.py route.v TOP CLK_NS [--cycles N]

Prints the testbench. After reset, every input bit except the clock and the
reset takes a new random value each clock, so it toggles in half of the clocks.
The run writes activity.vcd for power.tcl. Use your own testbench instead when
the real workload matters: instance `dut` of a module `tb_power`.
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

RESET = re.compile(r"^(a?rst|a?reset)(_?n|_b)?$", re.IGNORECASE)


def ports(netlist: str, top: str) -> list[tuple[str, int, int, str]]:
    """(direction, msb, lsb, name) of every port of `top` in a structural netlist."""
    found = re.search(rf"^module\s+{re.escape(top)}\s*\((.*?)\)\s*;(.*?)^endmodule",
                      netlist, re.MULTILINE | re.DOTALL)
    if not found:
        raise ValueError(f"module {top} is not in the netlist")
    result = []
    for direction, msb, lsb, names in re.findall(
            r"^\s*(input|output)\s+(?:\[(\d+):(\d+)\]\s*)?([^;]+);", found.group(2), re.MULTILINE):
        for name in names.split(","):
            result.append((direction, int(msb or 0), int(lsb or 0), name.strip()))
    return result


def testbench(netlist: str, top: str, period: float, cycles: int) -> str:
    every = ports(netlist, top)
    if not any(name == "clk" for _, _, _, name in every):
        raise ValueError(f"module {top} has no clk port")
    drive, lines, reset = [], [], None
    for direction, msb, lsb, name in every:
        size = f"[{msb}:{lsb}] " if msb != lsb else ""
        lines.append(f"    {'reg' if direction == 'input' else 'wire'} {size}{name};")
        if direction == "input" and name != "clk":
            if RESET.match(name):
                reset = name
            else:
                drive.append((name, msb - lsb + 1))
    active = reset is not None and not reset.lower().endswith(("n", "_b"))
    on, off = ("1'b1", "1'b0") if active else ("1'b0", "1'b1")
    words = [f"{{{', '.join(['$random(seed)'] * ((width + 31) // 32))}}}" for _, width in drive]
    zero = [f"        {name} = 0;" for name, _ in drive]
    new = [f"            {name} = {word};" for (name, _), word in zip(drive, words)]
    first = 8 * period
    return "\n".join([
        "`timescale 1ns / 1ps", "module tb_power;", *lines,
        "    integer seed, i;",
        f"    {top} dut ({', '.join(f'.{n}({n})' for _, _, _, n in every)});",
        '    initial $sdf_annotate("route.sdf", dut);',
        f"    initial begin clk = 1'b0; forever #{period / 2:g} clk = ~clk; end",
        "    initial begin",
        "        seed = 1;", *zero,
        *([f"        {reset} = {on};", f"        #{first:g} {reset} = {off};"] if reset else [f"        #{first:g};"]),
        f"        for (i = 0; i < {cycles + 64}; i = i + 1) begin",
        "            @(posedge clk);",
        f"            #{0.2 * period:g};", *new,
        '            if (i == 63) begin $dumpfile("activity.vcd"); $dumpvars(0, dut); end',
        "        end",
        "        $finish;", "    end", "endmodule", ""])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("netlist")
    parser.add_argument("top")
    parser.add_argument("period", type=float)
    parser.add_argument("--cycles", type=int, default=1000)
    args = parser.parse_args()
    print(testbench(pathlib.Path(args.netlist).read_text(encoding="utf-8"), args.top, args.period, args.cycles))
    return 0


if __name__ == "__main__":
    sys.exit(main())
