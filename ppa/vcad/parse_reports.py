#!/usr/bin/env python3
"""Collect PPA numbers from ppa/runs/<config>/<tool>/ into CSV files.

    python3 parse_reports.py <runs_dir> <results_dir> [--hier] [--hier-depth N]

Writes ppa_vivado.csv and ppa_quartus.csv. Missing or failed runs are
left out. With --hier it also writes ppa_vivado_hier.csv, one row per
instance of the Vivado hierarchical utilisation report, down to N levels
below the top (default 2).

Only the standard library is used, so it runs on the VCAD VM as is.

Columns
  ppa_vivado.csv       config, part, tool, clock_ns, wns_ns, wpws_ns,
                       min_period_ns, clock_buffer_fmax_mhz, fmax_mhz, lut,
                       lutram, ff, carry, bram, uram, dsp, dyn_power_w,
                       static_power_w
  ppa_quartus.csv      config, part, tool, clock_ns, alm, ff, ram_blocks,
                       ram_bits, dsp, fmax_mhz, restricted_fmax_mhz
  ppa_vivado_hier.csv  config, instance, lut, ff, bram, dsp

Fmax (Vivado) is the lowest of three limits:
  logic         1000 / (clock_ns - wns_ns)
  cells         1000 / min_period_ns, the largest requirement in the "Pulse
                Width Checks" of the timing report: a minimum period per cell
                type, or twice a minimum high or low pulse width. A report
                without that list falls back to 1000 / (clock_ns - wpws_ns).
  clock buffer  clock_buffer_fmax_mhz, the data-sheet limit of the global
                clock buffer of the part (BUFG_FMAX_MHZ). An out-of-context
                run has no clock buffer, so the tool does not check it.
bram counts RAMB36 tiles; a RAMB18 is 0.5.
"""
import argparse
import csv
import os
import re
import sys


# Clock-buffer limit per part: BUFGCE FMAX, DS925, speed grade -2 at 0.85 V.
# Add the parts you target; a part that is not listed gets no buffer cap.
BUFG_FMAX_MHZ = {"xczu7ev-ffvc1156-2-e": 775.0}


def read(path):
    """File contents, or an empty string when the file is missing."""
    try:
        with open(path, errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def kv(path):
    """summary.txt written by the Tcl scripts: one 'key value' pair per line."""
    out = {}
    for line in read(path).splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2:
            out[parts[0]] = parts[1].strip()
    return out


def num(s):
    """Float from a report field ('1,234', ' 0.5 '), or None."""
    try:
        return float(str(s).replace(",", ""))
    except ValueError:
        return None


def util_row(text, name, frac=False):
    """'Used' column of one row of a Vivado utilisation table, 0 if absent.

    Counts are whole numbers, except block RAM tiles, where a RAMB18 is half a
    tile: with frac=True a fractional value is kept (0.5, 1.5, ...)."""
    m = re.search(r"^\|\s*" + re.escape(name) + r"\s*\|\s*([\d.]+)\s*\|", text, re.M)
    if not m:
        return 0
    v = float(m.group(1))
    return v if frac and v != int(v) else int(v)


def pulse_min_period(timing_report):
    """Shortest clock period the cells allow, in ns, from the "Pulse Width
    Checks" of a Vivado timing report; 0.0 when the report has none.

    Each line names a check and its requirement. A minimum period applies as it
    is. A minimum high or low pulse width is half a period, so it counts twice.
    """
    period = 0.0
    for kind, req in re.findall(
            r"^(Min Period|Low Pulse Width|High Pulse Width)\s+\S+\s+\S+\s+\S+\s+([\d.]+)\s",
            timing_report, re.M):
        period = max(period, float(req) * (1.0 if kind == "Min Period" else 2.0))
    return period


def vivado_fmax(clk, wns, wpws=None, min_period=None, buffer_mhz=None):
    """Fmax in MHz: the logic limit 1000 / (clk - wns), capped by the cells'
    minimum period and by the clock buffer. None when clk or wns do not allow it.

    min_period is the result of pulse_min_period(). Without it the worst
    pulse-width slack stands in: clk - wpws is exact for a minimum-period check
    and optimistic for a pulse-width check.
    """
    if not clk or wns is None or clk - wns <= 0:
        return None
    fmax = 1000.0 / (clk - wns)
    if min_period:
        fmax = min(fmax, 1000.0 / min_period)
    elif wpws is not None and clk - wpws > 0:
        fmax = min(fmax, 1000.0 / (clk - wpws))
    if buffer_mhz:
        fmax = min(fmax, buffer_mhz)
    return fmax


def vivado(d):
    s = kv(os.path.join(d, "summary.txt"))
    util = read(os.path.join(d, "util.rpt"))
    tim = read(os.path.join(d, "timing.rpt"))
    pwr = read(os.path.join(d, "power.rpt"))
    if not util:
        return None
    clk = num(s.get("clock_ns"))
    wns = num(s.get("wns_ns"))
    # Design Timing Summary: WNS TNS ... WHS THS ... WPWS TPWS ...
    wpws = None
    m = re.search(r"WNS\(ns\).*?\n\s*-+.*?\n\s*(.+)\n", tim)
    if m:
        vals = m.group(1).split()
        if len(vals) >= 9:
            wpws = num(vals[8])
    min_period = pulse_min_period(tim)
    buf = BUFG_FMAX_MHZ.get(s.get("part", "").lower())
    fmax = vivado_fmax(clk, wns, wpws, min_period, buf)
    dyn = re.search(r"Dynamic \(W\)\s*\|\s*([\d.]+)", pwr)
    sta = re.search(r"Device Static \(W\)\s*\|\s*([\d.]+)", pwr)
    return {
        "part": s.get("part", ""), "tool": "Vivado " + s.get("version", ""),
        "clock_ns": clk, "wns_ns": wns, "wpws_ns": wpws,
        "min_period_ns": min_period or "", "clock_buffer_fmax_mhz": buf or "",
        "fmax_mhz": round(fmax, 1) if fmax else "",
        "lut": util_row(util, "CLB LUTs") or util_row(util, "Slice LUTs"),
        "lutram": util_row(util, "LUT as Memory"),
        "ff": util_row(util, "CLB Registers") or util_row(util, "Slice Registers"),
        "carry": util_row(util, "CARRY8"),
        "bram": util_row(util, "Block RAM Tile", frac=True),
        "uram": util_row(util, "URAM"),
        "dsp": util_row(util, "DSPs"),
        "dyn_power_w": num(dyn.group(1)) if dyn else "",
        "static_power_w": num(sta.group(1)) if sta else "",
    }


def quartus(d):
    s = kv(os.path.join(d, "summary.txt"))
    fit = sta = ""
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if f.endswith(".fit.summary"):
            fit = read(os.path.join(d, f))
        if f.endswith(".sta.rpt"):
            sta = read(os.path.join(d, f))
    if not fit or s.get("ok") != "1":
        return None

    def field(name):
        m = re.search(re.escape(name) + r"\s*:\s*([\d,]+)", fit)
        return int(m.group(1).replace(",", "")) if m else 0

    # First row of the first Fmax Summary table: the slowest timing corner.
    fmax = rfmax = None
    i = sta.find("; Fmax Summary")
    m = re.search(r"; ([\d.]+) MHz\s*; ([\d.]+) MHz", sta[i:]) if i >= 0 else None
    if m:
        fmax, rfmax = float(m.group(1)), float(m.group(2))
    dev = re.search(r"Device : (\S+)", fit)
    ver = re.search(r"Version : ([\d.]+ Build \d+)", fit)
    return {
        "part": dev.group(1) if dev else s.get("part", ""),
        "tool": "Quartus Pro " + (ver.group(1) if ver else ""),
        "clock_ns": num(s.get("clock_ns")),
        "alm": field("Logic utilization (in ALMs)"),
        "ff": field("Total dedicated logic registers"),
        "ram_blocks": field("Total RAM Blocks"),
        "ram_bits": field("Total block memory bits"),
        "dsp": field("Total DSP Blocks"),
        "fmax_mhz": fmax or "", "restricted_fmax_mhz": rfmax or "",
    }


def vivado_hier(d, depth=2):
    """Rows of util_hier.rpt (report_utilization -hierarchical) down to `depth`
    levels below the top instance.

    The report is one table. The Instance column is indented by two spaces per
    hierarchy level; a row named '(module)' holds the logic that sits directly
    in its parent. Columns are found by their header names, so the parser does
    not depend on the column order or on optional columns such as URAM.
    """
    text = read(os.path.join(d, "util_hier.rpt"))
    header = None
    stack, rows = [], []
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cells = line.rstrip().strip("|").split("|")
        if header is None:
            names = [c.strip() for c in cells]
            if names and names[0] == "Instance":
                header = names
            continue
        if len(cells) != len(header) or cells[0].strip() == "Instance":
            continue
        name = cells[0].strip()
        level = max(0, (len(cells[0]) - len(cells[0].lstrip(" ")) - 1) // 2)
        del stack[level:]
        stack.append(name)
        if level > depth:
            continue
        col = {h: (num(c) or 0) for h, c in zip(header[1:], cells[1:])}
        dsp = next((v for h, v in col.items() if h.startswith("DSP")), 0)
        bram = col.get("RAMB36", 0) + col.get("RAMB18", 0) / 2.0
        rows.append({
            "instance": "/".join(stack),
            "lut": int(col.get("Total LUTs", 0)),
            "ff": int(col.get("FFs", 0)),
            "bram": int(bram) if bram == int(bram) else bram,
            "dsp": int(dsp),
        })
    return rows


PARSERS = {"vivado": vivado, "quartus": quartus}


def write_csv(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Collect PPA numbers from tool reports into CSV files.")
    ap.add_argument("runs", help="directory with <config>/<tool>/ run folders")
    ap.add_argument("out", help="directory for the CSV files")
    ap.add_argument("--hier", action="store_true",
                    help="also write ppa_vivado_hier.csv from util_hier.rpt")
    ap.add_argument("--hier-depth", type=int, default=2, metavar="N",
                    help="hierarchy levels below the top to keep (default 2)")
    a = ap.parse_args(argv)
    if not os.path.isdir(a.runs):
        sys.exit(f"parse_reports: no such directory: {a.runs}")
    os.makedirs(a.out, exist_ok=True)
    configs = sorted(c for c in os.listdir(a.runs) if os.path.isdir(os.path.join(a.runs, c)))
    for tool, fn in PARSERS.items():
        rows = []
        for cfg in configs:
            d = os.path.join(a.runs, cfg, tool)
            if os.path.isdir(d):
                r = fn(d)
                if r:
                    rows.append({"config": cfg, **r})
                else:
                    print(f"{tool}: {cfg} has no usable reports, left out", file=sys.stderr)
        if rows:
            write_csv(os.path.join(a.out, f"ppa_{tool}.csv"), rows)
            print(f"{tool}: {len(rows)} rows")
    if a.hier:
        rows = []
        for cfg in configs:
            d = os.path.join(a.runs, cfg, "vivado")
            rows += [{"config": cfg, **r} for r in vivado_hier(d, a.hier_depth)]
        if rows:
            write_csv(os.path.join(a.out, "ppa_vivado_hier.csv"), rows)
            print(f"vivado hierarchy: {len(rows)} rows")
        else:
            print("vivado hierarchy: no util_hier.rpt found", file=sys.stderr)


if __name__ == "__main__":
    main()
