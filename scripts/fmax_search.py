#!/usr/bin/env python3
"""Find the maximum clock frequency of each configuration: the tight-clock
method and an optional bisection over the clock constraint.

This script never launches a tool. It reads the parsed results in
ppa/results/, prints what they say about Fmax, and writes the config list of
the next round, which you run with the normal flow:

    python scripts/fmax_search.py report                 # what the results say
    python scripts/fmax_search.py sweep --periods 2.0,2.5,3.0
    python scripts/fmax_search.py next                   # one bisection step
    PPA_CONFIGS=ppa/configs_fmax.txt bash ppa/vcad/run_ppa.sh vivado

The tight-clock method (one run per configuration)
--------------------------------------------------
Place and route stop optimising once timing is met, so a loose clock hides
how fast the design can go. Constrain the clock tighter than the design can
reach (CLK_NS of 2.0 to 2.5 for logic that should run at 400 MHz or more) and
read the worst negative slack (WNS):

    achieved period = T - WNS            (WNS is negative when timing fails)
    Fmax            = 1 / (T - WNS)

Fmax is capped by two limits that no amount of pipelining removes: the
minimum period of the cells (flip-flops, RAM and DSP blocks), which the timing
report lists under its pulse-width checks, and the data-sheet limit of the
global clock buffer, which an out-of-context run does not check.
ppa/vcad/parse_reports.py applies both steps and stores the result as
fmax_mhz. For Quartus the timing analyzer reports the (restricted) Fmax
itself.

The method is a good estimate when the constraint is close to the result. If
the clock is far too tight, the tools give up early and the result gets
worse; if it is loose, they stop early. `report` flags both cases.

Bisection (several runs per configuration)
------------------------------------------
To find the tightest constraint that is actually met, `next` keeps a bracket
for each configuration: `fail`, the largest period that missed timing, and
`pass`, the smallest period that met it.

    no failing run yet   try 10 % below the best achieved period
    no passing run yet   try the best achieved period (or 10 % above the
                         largest failing period, if that was tried already)
    both                 try the midpoint, until pass - fail <= --tol

Each proposed run is a copy of the base configuration with a new CLK_NS and
the name <NAME>__t<period in ps>, written to ppa/configs_fmax.txt. The
results of all rounds stay in the same CSV, keyed by these names, so `next`
and `report` see the whole history. The README table only lists the names in
ppa/configs.txt and is not affected.

Only the standard library is used.
"""
from __future__ import annotations

import argparse
import csv
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SUFFIX = re.compile(r"^(?P<base>.+)__t(?P<ps>\d+)$")
EPS = 1e-9


# ----------------------------------------------------------------------------
# Tight-clock arithmetic
# ----------------------------------------------------------------------------
def achieved_period(clock_ns, wns_ns, wpws_ns=None, min_period_ns=None, buffer_mhz=None):
    """Shortest clock period the routed design supports, in ns: T - WNS, but
    not below the cells' minimum period or the clock buffer's.

    Without min_period_ns the worst pulse-width slack stands in (T - WPWS)."""
    period = clock_ns - wns_ns
    if min_period_ns:
        period = max(period, min_period_ns)
    elif wpws_ns is not None:
        period = max(period, clock_ns - wpws_ns)
    if buffer_mhz:
        period = max(period, 1000.0 / buffer_mhz)
    if period <= 0:
        raise ValueError("slack is larger than the clock period")
    return period


def fmax_mhz(clock_ns, wns_ns, wpws_ns=None, min_period_ns=None, buffer_mhz=None):
    """Fmax = 1 / (T - WNS), capped by the cell and clock-buffer limits, in MHz."""
    return 1000.0 / achieved_period(clock_ns, wns_ns, wpws_ns, min_period_ns, buffer_mhz)


def tightness(clock_ns, period_ns):
    """How the constraint relates to the result: 'ok' when the achieved period
    is within 15 % of the constraint, else 'loose' (timing met with a large
    margin, the tool stopped early) or 'overtight' (missed by a large margin)."""
    ratio = period_ns / clock_ns
    if ratio < 0.85:
        return "loose"
    if ratio > 1.15:
        return "overtight"
    return "ok"


# ----------------------------------------------------------------------------
# Config names and files
# ----------------------------------------------------------------------------
def variant_name(base, clock_ns):
    """Name of the copy of `base` constrained to clock_ns: <base>__t<ps>."""
    return f"{base}__t{round(clock_ns * 1000):d}"


def split_name(name):
    """(base name, True if this is a generated clock variant)."""
    m = SUFFIX.match(name)
    return (m.group("base"), True) if m else (name, False)


def read_configs(path):
    """[(name, top, clock_ns, params)] from a config list; params stay text."""
    out = []
    for line in pathlib.Path(path).read_text(encoding="utf-8").splitlines():
        parts = line.split("#", 1)[0].split()
        if not parts:
            continue
        if len(parts) != 4:
            raise ValueError(f"{path}: expected NAME TOP CLK_NS PARAMS, got {line!r}")
        out.append((parts[0], parts[1], float(parts[2]), parts[3]))
    return out


def format_configs(rows, header):
    """Text of a config list."""
    lines = [f"# {h}" for h in header] + ["# NAME TOP CLK_NS PARAMS"]
    lines += [f"{name} {top} {clk:.3f} {params}" for name, top, clk, params in rows]
    return "\n".join(lines) + "\n"


def expand(configs, periods):
    """Copies of every base configuration at each of the given clock periods."""
    rows = []
    for name, top, _clk, params in configs:
        if split_name(name)[1]:
            continue
        for t in periods:
            rows.append((variant_name(name, t), top, t, params))
    return rows


# ----------------------------------------------------------------------------
# Results
# ----------------------------------------------------------------------------
def read_results(path):
    """{base name: [(clock_ns, achieved period in ns), ...]} from a parsed CSV.

    Works for ppa_vivado.csv (fmax_mhz already includes the pulse-width cap)
    and ppa_quartus.csv (restricted_fmax_mhz, else fmax_mhz). Rows without a
    clock or an Fmax are skipped."""
    runs = {}
    p = pathlib.Path(path)
    if not p.exists():
        return runs
    with open(p, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                clk = float(r["clock_ns"])
                fmax = float(r.get("restricted_fmax_mhz") or r["fmax_mhz"])
            except (KeyError, TypeError, ValueError):
                continue
            if clk <= 0 or fmax <= 0:
                continue
            base = split_name(r["config"])[0]
            runs.setdefault(base, []).append((clk, 1000.0 / fmax))
    for obs in runs.values():
        obs.sort()
    return runs


def bracket(obs):
    """(fail, pass) of a list of (clock_ns, achieved_ns): the largest period
    that missed timing and the smallest that met it. Either can be None.
    A failing run above the smallest passing period is tool noise and is not
    used as the lower bound."""
    passing = [t for t, p in obs if p <= t + EPS]
    t_pass = min(passing) if passing else None
    failing = [t for t, p in obs if p > t + EPS and (t_pass is None or t < t_pass)]
    return (max(failing) if failing else None), t_pass


def next_period(obs, tol=0.05, step=0.01, t_min=0.5, t_max=50.0):
    """Clock period to try next for one configuration, or None when the search
    has converged (pass - fail <= tol) or cannot continue.

    obs is the history [(clock_ns, achieved_ns), ...]. The result is rounded
    to a multiple of `step` and kept inside [t_min, t_max]."""
    if not obs:
        return None
    t_fail, t_pass = bracket(obs)
    best = min(p for _t, p in obs)
    tried = {round(t / step) for t, _p in obs}
    if t_fail is not None and t_pass is not None:
        if t_pass - t_fail <= tol + EPS:
            return None
        cand = (t_fail + t_pass) / 2
    elif t_pass is not None:                    # everything met timing: go tighter
        cand = min(best, t_pass) * 0.9
    else:                                       # nothing met timing: relax
        cand = best if best > t_fail + EPS else t_fail * 1.1
    cand = min(max(cand, t_min), t_max)
    q = round(cand / step)
    lo = round(t_fail / step) if t_fail is not None else None
    hi = round(t_pass / step) if t_pass is not None else None
    # Stay strictly inside the bracket and never repeat a run.
    if hi is not None and q >= hi:
        q = hi - 1
    if lo is not None and q <= lo:
        q = lo + 1
    if q in tried or (hi is not None and q >= hi) or q * step < t_min - EPS or q * step > t_max + EPS:
        return None
    return round(q * step, 6)


def summary(obs, tol=0.05):
    """Facts about one configuration's history, for the report."""
    t_fail, t_pass = bracket(obs)
    best_t, best_p = min(obs, key=lambda o: o[1])
    return {
        "runs": len(obs),
        "fmax_tight_mhz": 1000.0 / best_p,
        "at_clock_ns": best_t,
        "tightness": tightness(best_t, best_p),
        "fail_ns": t_fail,
        "pass_ns": t_pass,
        "fmax_met_mhz": 1000.0 / t_pass if t_pass is not None else None,
        "converged": t_fail is not None and t_pass is not None and t_pass - t_fail <= tol + EPS,
    }


# ----------------------------------------------------------------------------
# Commands
# ----------------------------------------------------------------------------
def fmt(x, nd=3):
    return "-" if x is None else f"{x:.{nd}f}"


def cmd_report(a):
    runs = read_results(a.results)
    if not runs:
        print(f"no results in {a.results}")
        return 1
    print(f"{'config':<24} {'runs':>4} {'Fmax tight':>11} {'at CLK_NS':>9} {'constraint':>10} "
          f"{'fail ns':>8} {'pass ns':>8} {'Fmax met':>9}")
    rows = []
    for base in sorted(runs):
        s = summary(runs[base], a.tol)
        rows.append({"config": base, **s})
        print(f"{base:<24} {s['runs']:>4} {s['fmax_tight_mhz']:>11.1f} {s['at_clock_ns']:>9.3f} "
              f"{s['tightness']:>10} {fmt(s['fail_ns']):>8} {fmt(s['pass_ns']):>8} "
              f"{fmt(s['fmax_met_mhz'], 1):>9}" + ("  converged" if s["converged"] else ""))
    if a.csv:
        out = pathlib.Path(a.csv)
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), lineterminator="\n")
            w.writeheader()
            for r in rows:
                w.writerow({k: (round(v, 3) if isinstance(v, float) else ("" if v is None else v))
                            for k, v in r.items()})
        print(f"wrote {out}")
    return 0


def cmd_sweep(a):
    try:
        periods = sorted({float(p) for p in a.periods.split(",") if p.strip()})
    except ValueError:
        print("--periods needs comma-separated numbers, for example 2.0,2.5,3.0", file=sys.stderr)
        return 2
    if not periods or min(periods) <= 0:
        print("--periods needs positive clock periods in ns", file=sys.stderr)
        return 2
    rows = expand(read_configs(a.configs), periods)
    text = format_configs(rows, ["Clock sweep written by scripts/fmax_search.py sweep.",
                                 f"Run with: PPA_CONFIGS={a.out} bash ppa/vcad/run_ppa.sh"])
    pathlib.Path(a.out).write_text(text, encoding="utf-8", newline="\n")
    print(f"{a.out}: {len(rows)} runs ({len(periods)} periods)")
    return 0


def cmd_next(a):
    runs = read_results(a.results)
    rows, waiting = [], []
    for name, top, _clk, params in read_configs(a.configs):
        base, is_variant = split_name(name)
        if is_variant:
            continue
        obs = runs.get(base, [])
        if not obs:
            waiting.append(base)
            continue
        t = next_period(obs, a.tol, a.step, a.min, a.max)
        s = summary(obs, a.tol)
        state = "converged" if s["converged"] else ("stop" if t is None else f"try {t:.3f} ns")
        print(f"{base:<24} fail {fmt(s['fail_ns']):>7}  pass {fmt(s['pass_ns']):>7}  {state}")
        if t is not None:
            rows.append((variant_name(base, t), top, t, params))
    for base in waiting:
        print(f"{base:<24} no result yet: run the base configuration first")
    text = format_configs(rows, ["Next bisection round written by scripts/fmax_search.py next.",
                                 f"Run with: PPA_CONFIGS={a.out} bash ppa/vcad/run_ppa.sh"])
    pathlib.Path(a.out).write_text(text, encoding="utf-8", newline="\n")
    print(f"{a.out}: {len(rows)} runs")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Tight-clock Fmax and bisection over CLK_NS (writes config lists, runs no tool).",
        epilog="See the text at the top of this file for the method.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--configs", default=str(ROOT / "ppa" / "configs.txt"),
                       help="base config list (default ppa/configs.txt)")
        p.add_argument("--results", default=str(ROOT / "ppa" / "results" / "ppa_vivado.csv"),
                       help="parsed results CSV (default ppa/results/ppa_vivado.csv)")
        p.add_argument("--out", default=str(ROOT / "ppa" / "configs_fmax.txt"),
                       help="config list to write (default ppa/configs_fmax.txt)")
        p.add_argument("--tol", type=float, default=0.05,
                       help="stop when pass - fail <= TOL ns (default 0.05)")

    p = sub.add_parser("report", help="tight-clock Fmax and bracket of every configuration")
    common(p)
    p.add_argument("--csv", help="also write the report to this CSV file")
    p.set_defaults(fn=cmd_report)

    p = sub.add_parser("sweep", help="write copies of every configuration at fixed clock periods")
    common(p)
    p.add_argument("--periods", required=True, help="comma-separated clock periods in ns")
    p.set_defaults(fn=cmd_sweep)

    p = sub.add_parser("next", help="write the next bisection round")
    common(p)
    p.add_argument("--step", type=float, default=0.01, help="period resolution in ns (default 0.01)")
    p.add_argument("--min", type=float, default=0.5, help="smallest period to try (default 0.5)")
    p.add_argument("--max", type=float, default=50.0, help="largest period to try (default 50)")
    p.set_defaults(fn=cmd_next)

    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except (OSError, ValueError) as e:
        print(f"fmax_search: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
