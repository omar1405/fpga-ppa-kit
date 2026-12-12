#!/usr/bin/env python3
"""Self-checking regression of the three example designs with Icarus Verilog.

    python scripts/run_tests.py            # full regression
    python scripts/run_tests.py --quick    # short subset
    python scripts/run_tests.py --only fifo

For every case the script writes the input words, compiles the testbench with
the case's parameters, runs it, and compares each output word with the Python
model in model/examples_model.py. It also checks

  - the latency, in the runs without gaps or back-pressure,
  - the number of words a block accepts while its output is stalled,
  - the stream rules, through the monitor in tb/stream_tb.v.

Needs iverilog and vvp on PATH. Exits non-zero on any mismatch.
"""
from __future__ import annotations

import argparse
import itertools
import pathlib
import random
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "model"))
import examples_model as M  # noqa: E402

SKID = "examples/common/rtl/skid_buffer.v"
DUTS = {
    "mult_pipe": [SKID, "examples/pipelined_multiplier/rtl/mult_pipe.v"],
    "sync_fifo": ["examples/sync_fifo/rtl/sync_fifo.v"],
    "adder_tree": [SKID, "examples/adder_tree/rtl/adder_tree.v"],
}

# (GAP_PCT, STALL_PCT, BURST): source idle time, sink stall time, run length.
FLOW_FREE = (0, 0, 1)             # no gaps, no back-pressure: latency is checked
FLOW_MIX = (30, 30, 1)            # independent single-cycle gaps and stalls
FLOW_PUSH = (0, 70, 6)            # heavy back-pressure in bursts
FLOW_STARVE = (70, 0, 6)          # starved input in bursts
FLOW_BURSTY = (45, 45, 24)        # long bursts on both sides: fills and drains


class Case:
    """One simulation: a block, its parameters, the stimulus and the flow control."""

    def __init__(self, dut, params, words, expect, flow, latency=None, hold=0,
                 capacity=None, note=""):
        self.dut, self.params, self.words, self.expect = dut, params, words, expect
        self.gap, self.stall, self.burst = flow
        self.latency, self.hold, self.capacity, self.note = latency, hold, capacity, note

    @property
    def tag(self):
        p = "_".join(f"{k}{v}" for k, v in self.params.items())
        t = f"{self.dut}_{p}_g{self.gap}_s{self.stall}_b{self.burst}"
        return t + (f"_hold{self.hold}" if self.hold else "") + (f"_{self.note}" if self.note else "")


# ----------------------------------------------------------------------------
# Stimulus
# ----------------------------------------------------------------------------
def corner_values(width):
    """Values that stress carries and sign handling for a `width`-bit operand."""
    top = (1 << width) - 1
    msb = 1 << (width - 1)
    return sorted({0, 1, top, msb, msb - 1 if width > 1 else 0, top - 1 if width > 1 else top,
                   0x5555555555555555555555 & top, 0xAAAAAAAAAAAAAAAAAAAAAA & top})


def mult_cases(quick):
    cases = []

    def add(aw, bw, signed, stages, pairs, flow, **kw):
        words = [M.mult_pack(a, b, aw, bw) for a, b in pairs]
        exp = [M.mult_pipe(a, b, aw, bw, signed) for a, b in pairs]
        cases.append(Case("mult_pipe", dict(AW=aw, BW=bw, SIGNED=signed, STAGES=stages),
                          words, exp, flow, **kw))

    def randoms(aw, bw, n, seed):
        rng = random.Random(seed)
        pairs = list(itertools.product(corner_values(aw), corner_values(bw)))
        pairs += [(rng.getrandbits(aw), rng.getrandbits(bw)) for _ in range(n)]
        rng.shuffle(pairs)
        return pairs

    # Exhaustive: every operand pair of small multipliers.
    exhaustive = [(4, 4, 0, 1), (4, 4, 1, 2), (3, 5, 1, 3), (5, 3, 0, 2), (1, 1, 0, 1),
                  (1, 1, 1, 1), (1, 6, 1, 2), (6, 1, 0, 3), (2, 2, 1, 5)]
    for aw, bw, signed, stages in exhaustive[:3] if quick else exhaustive:
        pairs = list(itertools.product(range(1 << aw), range(1 << bw)))
        add(aw, bw, signed, stages, pairs, FLOW_MIX, note="exhaustive")

    # Random and corner operands on realistic sizes, each under several flows.
    sizes = [(18, 18, 1, 3), (27, 18, 1, 3), (27, 18, 1, 1), (17, 26, 0, 2), (32, 32, 0, 4),
             (32, 32, 1, 4), (64, 64, 1, 6), (64, 48, 0, 5), (9, 33, 1, 2)]
    flows = [FLOW_FREE, FLOW_MIX, FLOW_PUSH, FLOW_STARVE, FLOW_BURSTY]
    if quick:
        sizes, flows = sizes[:2], [FLOW_FREE, FLOW_MIX]
    for k, (aw, bw, signed, stages) in enumerate(sizes):
        for j, flow in enumerate(flows):
            lat = M.mult_latency(stages) if flow == FLOW_FREE else None
            add(aw, bw, signed, stages, randoms(aw, bw, 60 if quick else 300, 100 * k + j),
                flow, latency=lat)

    # Stalled output: the block must accept exactly STAGES + 2 words, then wait.
    for stages in ([3] if quick else [1, 2, 3, 6]):
        add(8, 8, 1, stages, randoms(8, 8, 40, 900 + stages), FLOW_FREE, hold=60,
            capacity=stages + 2)
    return cases


def adder_cases(quick):
    cases = []

    def add(n, w, signed, rows, flow, **kw):
        words = [M.adder_pack(r, w) for r in rows]
        exp = [M.adder_tree(r, w, signed) for r in rows]
        cases.append(Case("adder_tree", dict(N=n, W=w, SIGNED=signed), words, exp, flow, **kw))

    def randoms(n, w, count, seed):
        rng = random.Random(seed)
        top, msb = (1 << w) - 1, 1 << (w - 1)
        rows = [[top] * n, [0] * n, [msb] * n, [msb - 1 if w > 1 else 0] * n, [1] * n,
                [top if i % 2 else 0 for i in range(n)],
                [msb if i % 2 else top for i in range(n)]]
        rows += [[rng.getrandbits(w) for _ in range(n)] for _ in range(count)]
        rows += [[rng.choice(corner_values(w)) for _ in range(n)] for _ in range(count // 4)]
        rng.shuffle(rows)
        return rows

    # Exhaustive: every operand combination of small trees.
    exhaustive = [(2, 4, 0), (3, 3, 1), (4, 2, 1), (5, 2, 0), (2, 1, 1), (3, 1, 0), (7, 1, 1),
                  (3, 3, 0), (2, 5, 1)]
    for n, w, signed in exhaustive[:3] if quick else exhaustive:
        rows = [list(r) for r in itertools.product(range(1 << w), repeat=n)]
        add(n, w, signed, rows, FLOW_MIX, note="exhaustive")

    sizes = [(8, 16, 0), (5, 8, 1), (7, 12, 0), (16, 16, 1), (33, 9, 1), (64, 32, 0),
             (17, 64, 1), (2, 1, 0), (6, 10, 0)]
    flows = [FLOW_FREE, FLOW_MIX, FLOW_PUSH, FLOW_STARVE, FLOW_BURSTY]
    if quick:
        sizes, flows = sizes[:2], [FLOW_FREE, FLOW_MIX]
    for k, (n, w, signed) in enumerate(sizes):
        for j, flow in enumerate(flows):
            lat = M.adder_latency(n) if flow == FLOW_FREE else None
            add(n, w, signed, randoms(n, w, 40 if quick else 200, 100 * k + j), flow, latency=lat)

    # Stalled output: the tree holds one word per level plus two in the slice.
    for n in ([5] if quick else [2, 5, 8, 33]):
        add(n, 6, 0, randoms(n, 6, 40, 900 + n), FLOW_FREE, hold=60,
            capacity=M.clog2(n) + 2)
    return cases


def fifo_cases(quick):
    cases = []

    def add(dw, depth, count, flow, seed, **kw):
        rng = random.Random(seed)
        words = [rng.getrandbits(dw) for _ in range(count)]
        # A counting ramp at the start makes a dropped or repeated word obvious.
        for i in range(min(count, 64)):
            words[i] = i & ((1 << dw) - 1)
        cases.append(Case("sync_fifo", dict(DW=dw, DEPTH=depth), words, M.sync_fifo(words),
                          flow, **kw))

    sizes = [(8, 2), (8, 3), (1, 5), (32, 16), (12, 31), (72, 64), (32, 512), (9, 1000)]
    flows = [FLOW_FREE, FLOW_MIX, FLOW_PUSH, FLOW_STARVE, FLOW_BURSTY]
    if quick:
        sizes, flows = [(8, 3), (32, 16)], [FLOW_FREE, FLOW_BURSTY]
    for k, (dw, depth) in enumerate(sizes):
        for j, flow in enumerate(flows):
            # Enough words to wrap the pointers several times.
            count = min(6 * depth + 200, 400 if quick else 3000)
            lat = M.FIFO_LATENCY if flow == FLOW_FREE else None
            add(dw, depth, count, flow, 100 * k + j, latency=lat)

    # Stalled output: the FIFO must accept exactly DEPTH + 2 words (full), then
    # deliver all of them in order once the sink opens.
    for dw, depth in ([(8, 3)] if quick else [(8, 2), (8, 3), (16, 16), (8, 100), (32, 512)]):
        add(dw, depth, depth + 40, FLOW_FREE, 900 + depth, hold=depth + 30,
            capacity=M.fifo_capacity(depth))
        add(dw, depth, 3 * depth + 40, FLOW_MIX, 950 + depth, hold=2 * depth + 30,
            note="refill")
    return cases


# ----------------------------------------------------------------------------
# Simulation
# ----------------------------------------------------------------------------
def run_case(case, build, seed):
    tag = case.tag
    top = f"tb_{case.dut}"
    fin, fout, fx = (build / f"{tag}.{ext}" for ext in ("in.hex", "out.txt", "xfer.txt"))
    fin.write_text("".join(f"{w:x}\n" for w in case.words))
    n = len(case.words)
    defs = dict(case.params, NVEC=n, GAP_PCT=case.gap, STALL_PCT=case.stall, BURST=case.burst,
                HOLD=case.hold, SEED=seed, MAX_CYCLES=40 * n + case.hold + 2000)
    vvp = build / f"{tag}.vvp"
    cmd = ["iverilog", "-g2005", "-Wall", "-Wno-timescale", "-o", str(vvp), "-s", top]
    cmd += [f"-P{top}.{k}={v}" for k, v in defs.items()]
    cmd += [f'-P{top}.IN_FILE="{fin.as_posix()}"', f'-P{top}.OUT_FILE="{fout.as_posix()}"',
            f'-P{top}.XFER_FILE="{fx.as_posix()}"']
    cmd += [str(ROOT / f) for f in DUTS[case.dut]]
    cmd += [str(ROOT / "tb" / "stream_tb.v"), str(ROOT / "tb" / f"{top}.v")]
    comp = subprocess.run(cmd, capture_output=True, text=True)
    problems = []
    if comp.returncode != 0 or "warning" in comp.stderr.lower():
        problems.append("iverilog: " + comp.stderr.strip()[-800:])
    if comp.returncode != 0:
        return problems, 0
    sim = subprocess.run(["vvp", "-n", str(vvp)], capture_output=True, text=True, cwd=ROOT)
    if "PASS" not in sim.stdout or "ERROR" in sim.stdout or "FAIL" in sim.stdout:
        problems.append("testbench: " + sim.stdout.strip()[-800:])

    out = [l.split() for l in fout.read_text().splitlines() if l.strip()] if fout.exists() else []
    out_cycles = [int(c) for c, _ in out]
    got = [int(d, 16) if "x" not in d.lower() else None for _, d in out]
    in_cycles = [int(l) for l in fx.read_text().split()] if fx.exists() else []

    if len(got) != len(case.expect):
        problems.append(f"{len(got)} output words, expected {len(case.expect)}")
    bad = [i for i, (g, e) in enumerate(zip(got, case.expect)) if g != e]
    for i in bad[:4]:
        g = "x" if got[i] is None else f"{got[i]:x}"
        problems.append(f"word {i}: input {case.words[i]:x} gave {g}, expected {case.expect[i]:x}")
    if len(bad) > 4:
        problems.append(f"... {len(bad)} mismatching words in total")

    if case.latency is not None and len(in_cycles) == len(out_cycles) == n:
        lats = {o - i for i, o in zip(in_cycles, out_cycles)}
        if lats != {case.latency}:
            problems.append(f"latency {sorted(lats)}, expected {case.latency}")
        # Without stalls the block must also keep one word per clock.
        if in_cycles[-1] - in_cycles[0] != n - 1:
            problems.append("input was not accepted on every clock")
    if case.capacity is not None:
        taken = sum(1 for c in in_cycles if c < case.hold)
        if taken != case.capacity:
            problems.append(f"accepted {taken} words while stalled, expected {case.capacity}")
        if out_cycles and out_cycles[0] < case.hold:
            problems.append("output transfer while m_tready was low")
    return problems, len(case.expect)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--quick", action="store_true", help="short subset (under a minute)")
    ap.add_argument("--only", choices=["mult", "adder", "fifo"], help="run one block only")
    ap.add_argument("-v", "--verbose", action="store_true", help="print every case")
    a = ap.parse_args()
    build = ROOT / "build" / "sim"
    build.mkdir(parents=True, exist_ok=True)

    groups = {"mult": mult_cases, "adder": adder_cases, "fifo": fifo_cases}
    failed = total_words = total_cases = 0
    for name, make in groups.items():
        if a.only and a.only != name:
            continue
        cases = make(a.quick)
        g_fail = g_words = 0
        for k, case in enumerate(cases):
            problems, words = run_case(case, build, seed=1000 + k)
            g_words += words
            if problems:
                g_fail += 1
                print(f"[FAIL] {case.tag}")
                for p in problems:
                    print("       " + p)
            elif a.verbose:
                print(f"[PASS] {case.tag} ({words} words)")
        print(f"{cases[0].dut}: {len(cases) - g_fail}/{len(cases)} cases passed, "
              f"{g_words} output words checked")
        failed += g_fail
        total_cases += len(cases)
        total_words += g_words
    print(f"TOTAL: {total_cases - failed}/{total_cases} cases passed, "
          f"{total_words} output words checked")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
