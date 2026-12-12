"""End-to-end Yosys flow on the three example designs.

Each example is synthesized through its own files.txt and configs.txt. The
checks are on the inferred resources (DSP blocks, block RAM, LUT RAM, carry
chains), not on exact LUT counts, which change between Yosys versions.
"""
import csv
import pathlib
import shutil

import pytest

import run_yosys as ry

pytestmark = pytest.mark.yosys
EXAMPLES = ["pipelined_multiplier", "sync_fifo", "adder_tree"]
ROOT = pathlib.Path(__file__).resolve().parents[1]


def read_csv(path):
    with open(path, newline="") as f:
        return {r["config"]: r for r in csv.DictReader(f)}


@pytest.fixture(scope="session")
def flow():
    """Run the flow once per example; {example: (exit code, rows, alm rows, run dir)}.

    The output goes to build/test_yosys_flow/ in the repository (ignored by
    git), so the run folders can be inspected after a failure."""
    assert shutil.which("yosys"), "yosys must be on PATH for the end-to-end tests"
    root = ROOT
    out = {}
    for ex in EXAMPLES:
        tmp = root / "build" / "test_yosys_flow" / ex
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        rc = ry.main(["--root", str(root),
                      "--files", str(root / "examples" / ex / "files.txt"),
                      "--configs", str(root / "examples" / ex / "configs.txt"),
                      "--out", str(tmp / "ppa_yosys.csv"), "--runs", str(tmp / "runs"), "--alm"])
        out[ex] = (rc, read_csv(tmp / "ppa_yosys.csv"), read_csv(tmp / "ppa_yosys_alm.csv"),
                   tmp / "runs")
    return out


def num(row, key):
    return float(row[key])


@pytest.mark.parametrize("ex", EXAMPLES)
def test_every_config_synthesizes(flow, root, ex):
    rc, rows, alm, runs = flow[ex]
    names = [c[0] for c in ry.read_configs(root / "examples" / ex / "configs.txt")]
    assert rc == 0
    assert list(rows) == names and list(alm) == names
    for name in names:
        assert list(rows[name].keys()) == ry.XILINX_COLUMNS
        assert list(alm[name].keys()) == ry.ALM_COLUMNS
        assert rows[name]["family"] == "xcup" and rows[name]["tool"].startswith("Yosys ")
        assert num(rows[name], "ff") > 0 and num(rows[name], "lut") > 0
        assert num(alm[name], "ff") > 0
        for sub in ("yosys", "yosys_alm"):
            for f in ("run.ys", "yosys.log", "stat.txt"):
                assert (runs / name / sub / f).is_file()
        # No I/O or clock buffers: the block is synthesized out of context.
        stat = (runs / name / "yosys" / "stat.txt").read_text()
        assert "IBUF" not in stat and "BUFG" not in stat


def test_multiplier_infers_dsp_blocks(flow):
    _, rows, alm, _ = flow["pipelined_multiplier"]
    for name in ("mul_s27x18_p1", "mul_s27x18_p3"):
        assert num(rows[name], "dsp") == 1            # 27 x 18 signed fits one DSP48E2
        assert num(rows[name], "bram") == 0
        assert num(alm[name], "dsp") >= 1
    assert num(rows["mul_u32x32_p4"], "dsp") >= 2     # wider than one DSP block
    # More pipeline stages cost registers, not logic.
    assert num(rows["mul_s27x18_p3"], "ff") >= num(rows["mul_s27x18_p1"], "ff")


def test_fifo_infers_lut_ram_then_block_ram(flow):
    _, rows, alm, _ = flow["sync_fifo"]
    small, mid, big = rows["fifo_w8_d16"], rows["fifo_w32_d512"], rows["fifo_w64_d2048"]
    assert num(small, "bram") == 0 and num(small, "lutram") > 0     # 128 bits: LUT RAM
    assert 0 < num(mid, "bram") <= 1                                # 16 kbit: one RAMB18 or RAMB36
    assert num(mid, "lutram") == 0
    assert num(big, "bram") >= 3.5                                  # 128 kbit
    for r in (small, mid, big):
        assert num(r, "dsp") == 0
    assert num(alm["fifo_w32_d512"], "m10k") >= 2
    assert num(alm["fifo_w8_d16"], "m10k") == 0
    # The memory is in RAM primitives, not in flip-flops.
    assert num(big, "ff") < 300


def test_adder_tree_uses_carry_chains_only(flow):
    _, rows, alm, _ = flow["adder_tree"]
    carries = [num(rows[n], "carry") for n in ("add_n4_w16", "add_n16_w16", "add_n64_w32")]
    assert carries[0] > 0 and carries == sorted(carries)
    for name, r in rows.items():
        assert num(r, "dsp") == 0 and num(r, "bram") == 0 and num(r, "lutram") == 0
        assert num(alm[name], "alut_arith") > 0 and num(alm[name], "dsp") == 0
    # 3 adders of 16 and 17 bits; 15 adders; 63 adders: the cost grows with N.
    luts = [num(rows[n], "lut") for n in ("add_n4_w16", "add_n16_w16", "add_n64_w32")]
    assert luts == sorted(luts) and luts[2] > 10 * luts[0]


def test_failing_config_is_reported_and_left_out(root, tmp_path, capsys):
    cfg = tmp_path / "configs.txt"
    cfg.write_text("good sync_fifo 2.5 DW=4,DEPTH=8\n"
                   "bad_param sync_fifo 2.5 NO_SUCH_PARAM=4\n"
                   "bad_top no_such_module 2.5 -\n")
    args = ["--root", str(root), "--files", str(root / "examples" / "sync_fifo" / "files.txt"),
            "--configs", str(cfg), "--out", str(tmp_path / "o.csv"), "--runs", str(tmp_path / "r")]
    assert ry.main(args) == 1
    err = capsys.readouterr().err
    assert "[FAIL] xilinx bad_param" in err and "[FAIL] xilinx bad_top" in err
    assert list(read_csv(tmp_path / "o.csv")) == ["good"]

    # --only restricts the run, and an unknown name is an error.
    assert ry.main(args + ["--only", "good"]) == 0
    assert ry.main(args + ["--only", "nope"]) == 2


def test_committed_csv_covers_the_repo_configs(root):
    """ppa/results/ppa_yosys.csv is committed: one row per line of ppa/configs.txt."""
    rows = read_csv(root / "ppa" / "results" / "ppa_yosys.csv")
    names = [c[0] for c in ry.read_configs(root / "ppa" / "configs.txt")]
    assert list(rows) == names
    assert list(next(iter(rows.values())).keys()) == ry.XILINX_COLUMNS
