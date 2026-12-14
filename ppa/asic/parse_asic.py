#!/usr/bin/env python3
"""Collect the SKY130 runs in ppa/runs/<config>/asic/ into one CSV file.

    python3 parse_asic.py <runs_dir> <out.csv> [<blocks.csv>]

Only runs with a DONE file are read. Columns:
  config, library, tool, clock_ns
  setup_slack_ns, hold_slack_ns     worst slack after routing, ports included
  reg2reg_slack_ns                  worst setup slack between registers
  cells, cell_area_um2              placed logic, without filler cells
  core_area_um2                     area inside the core boundary
  drc, signal_opens                 routing rule violations, and signal nets
                                    with an open connection
  power_mw, internal_mw, switching_mw, leakage_mw,
  clock_mw, macro_mw                clock tree, and hard macros such as SRAM
  activity                          "simulation", or "default" (the tool's
                                    assumed toggle rate) without one
  annotated_pct                     nets with a simulated toggle count
The optional third file gets one row per block of a design that kept its
hierarchy: config, block (instance path), cells, cell_area_um2, power_mw.
Only the standard library is used (Python 3.6 or later).
"""
import csv
import pathlib
import re
import sys

COLUMNS = ["config", "library", "tool", "clock_ns", "setup_slack_ns", "hold_slack_ns",
           "reg2reg_slack_ns", "cells", "cell_area_um2", "core_area_um2", "drc",
           "signal_opens", "power_mw", "internal_mw", "switching_mw", "leakage_mw",
           "clock_mw", "macro_mw", "activity", "annotated_pct"]
SUPPLIES = {"VPWR", "VGND"}


def read(path):
    return path.read_text(errors="replace") if path.is_file() else ""


def key_values(text):
    pairs = (line.split(None, 1) for line in text.splitlines())
    return {p[0]: p[1].strip() for p in pairs if len(p) == 2}


def power(text):
    """Totals of an Innovus report_power file, in mW."""
    unit = re.search(r"Power Units = 1(mW|uW|W)", text)
    if not unit:
        return {}
    scale = {"W": 1e3, "mW": 1.0, "uW": 1e-3}[unit.group(1)]
    out = {}
    for column, label in (("internal_mw", "Total Internal Power"), ("switching_mw", "Total Switching Power"),
                          ("leakage_mw", "Total Leakage Power"), ("power_mw", "Total Power")):
        found = re.search(rf"^{label}:\s+(\S+)", text, re.MULTILINE)
        if found:
            out[column] = f"{float(found.group(1)) * scale:.4g}"
    clock = re.findall(r"^Clock \((?:Combinational|Sequential)\)\s+\S+\s+\S+\s+\S+\s+(\S+)", text, re.MULTILINE)
    if clock:
        out["clock_mw"] = f"{sum(map(float, clock)) * scale:.4g}"
    macro = re.search(r"^Macro\s+\S+\s+\S+\s+\S+\s+(\S+)", text, re.MULTILINE)
    if macro:
        out["macro_mw"] = f"{float(macro.group(1)) * scale:.4g}"
    return out


def drc_count(text):
    if "No DRC violations were found" in text:
        return "0"
    total = re.search(r"Total Violations\s*:\s*(\d+)", text)
    return total.group(1) if total else ""


def parse_run(folder):
    row = {"config": folder.parent.name}
    for key, value in key_values(read(folder / "summary.txt")).items():
        if key in COLUMNS:
            row[key] = value
    area = re.search(r"^-+\n\S+\s+(?:\S+\s+)?(\d+)\s+([\d.]+)", read(folder / "area.rpt"), re.MULTILINE)
    if area:
        row["cells"], row["cell_area_um2"] = area.groups()
    row["drc"] = drc_count(read(folder / "drc.rpt"))
    connectivity = read(folder / "connectivity.rpt")
    if connectivity:
        opens = set(re.findall(r"^Net (\S+?):", connectivity, re.MULTILINE)) - SUPPLIES
        row["signal_opens"] = str(len(opens))
    simulated = power(read(folder / "power.rpt"))
    row["activity"] = "simulation" if simulated else "default"
    row.update(simulated or power(read(folder / "power_default.rpt")))
    if simulated:
        coverage = re.search(r"Total annotation coverage.*= ([\d.]+)%", read(folder / "power.out"))
        row["annotated_pct"] = coverage.group(1) if coverage else ""
    return row


def block_rows(folder):
    """Cells, area and power of each instance of the design hierarchy."""
    text = read(folder / "power.rpt")
    scale = {"W": 1e3, "mW": 1.0, "uW": 1e-3}[(re.findall(r"Power Units = 1(mW|uW|W)", text) or ["mW"])[0]]
    # A long name has its numbers on the next line.
    number = r"\s+[\d.eE+-]+"
    powers = {name: float(total) * scale for name, total in re.findall(
        rf"^(\S+){number}{number}{number}\s+([\d.eE+-]+)\s+[\d.eE+-]+\s*$", text.partition("\nHierarchy ")[2], re.MULTILINE)}
    rows = []
    for name, cells, area in re.findall(r"^ +(\S+) +\S+ +(\d+) +([\d.]+)\s*$", read(folder / "area.rpt"), re.MULTILINE):
        if "RC_CG_" in name:    # clock gates
            continue
        rows.append({"config": folder.parent.name, "block": name, "cells": cells, "cell_area_um2": area,
                     "power_mw": f"{powers[name]:.4g}" if name in powers else ""})
    return rows


def main(argv):
    if len(argv) not in (3, 4):
        print(__doc__, file=sys.stderr)
        return 2
    rows = [parse_run(done.parent) for done in sorted(pathlib.Path(argv[1]).glob("*/asic/DONE"))]
    with open(argv[2], "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"{argv[2]}: {len(rows)} runs")
    if len(argv) == 4:
        with open(argv[3], "w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["config", "block", "cells", "cell_area_um2", "power_mw"],
                                    lineterminator="\n")
            writer.writeheader()
            for done in sorted(pathlib.Path(argv[1]).glob("*/asic/DONE")):
                writer.writerows(block_rows(done.parent))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
