"""ppa/vcad/parse_reports.py against hand-written report excerpts."""
import csv

import pytest

import parse_reports as pr

VIVADO_COLUMNS = ["config", "part", "tool", "clock_ns", "wns_ns", "wpws_ns", "min_period_ns",
                  "clock_buffer_fmax_mhz", "fmax_mhz", "lut", "lutram", "ff", "carry", "bram", "uram", "dsp",
                  "dyn_power_w", "static_power_w"]
QUARTUS_COLUMNS = ["config", "part", "tool", "clock_ns", "alm", "ff", "ram_blocks", "ram_bits",
                   "dsp", "fmax_mhz", "restricted_fmax_mhz"]
HIER_COLUMNS = ["config", "instance", "lut", "ff", "bram", "dsp"]


def rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------- Vivado
def test_vivado_met_timing(fixtures):
    r = pr.vivado(str(fixtures / "runs" / "alpha" / "vivado"))
    assert r == {
        "part": "xczu7ev-ffvc1156-2-e", "tool": "Vivado 2099.1",
        "clock_ns": 2.5, "wns_ns": 0.5, "wpws_ns": 0.7,
        "min_period_ns": "", "clock_buffer_fmax_mhz": 775.0, "fmax_mhz": 500.0,
        "lut": 1234, "lutram": 16, "ff": 2048, "carry": 12, "bram": 0, "uram": 0, "dsp": 2,
        "dyn_power_w": 0.012, "static_power_w": 0.59,
    }


def test_vivado_negative_slack_and_half_bram_tile(fixtures):
    r = pr.vivado(str(fixtures / "runs" / "beta" / "vivado"))
    assert r["wns_ns"] == -0.25
    assert r["fmax_mhz"] == 444.4            # 1000 / (2.0 + 0.25)
    assert r["bram"] == 0.5                  # one RAMB18 is half a tile
    assert (r["lut"], r["lutram"], r["ff"], r["carry"], r["dsp"]) == (310, 0, 422, 0, 0)
    assert r["dyn_power_w"] == 0.03


def test_vivado_fmax_is_capped_by_pulse_width(fixtures):
    r = pr.vivado(str(fixtures / "runs" / "epsilon" / "vivado"))
    # Logic alone would allow 1000 / (2.5 - 1.9) = 1667 MHz; the pulse-width
    # slack of 0.9 ns limits the clock to 1000 / (2.5 - 0.9) = 625 MHz.
    assert r["fmax_mhz"] == 625.0
    assert r["bram"] == 2 and isinstance(r["bram"], int)
    assert r["dyn_power_w"] == "" and r["static_power_w"] == ""     # no power report


def test_vivado_without_reports_is_left_out(fixtures, tmp_path):
    assert pr.vivado(str(fixtures / "runs" / "gamma" / "vivado")) is None
    assert pr.vivado(str(tmp_path / "missing")) is None


@pytest.mark.parametrize("clk, wns, wpws, expect", [
    (2.5, 0.5, None, 500.0),
    (2.5, 0.5, 0.7, 500.0),
    (2.5, 1.9, 0.9, 625.0),
    (2.0, -0.5, 0.4, 400.0),
    (2.5, None, 0.7, None),          # no setup path was timed
    (None, 0.1, 0.1, None),
    (2.5, 2.5, None, None),          # slack equal to the period: no finite Fmax
    (2.5, 0.5, 2.5, 500.0),          # degenerate pulse-width slack is ignored
])
def test_vivado_fmax(clk, wns, wpws, expect):
    got = pr.vivado_fmax(clk, wns, wpws)
    assert got == expect if expect is None else got == pytest.approx(expect)


PULSE_CHECKS = """\
Pulse Width Checks
Check Type        Corner  Lib Pin             Reference Pin  Required(ns)  Actual(ns)  Slack(ns)  Location  Pin
Min Period        n/a     RAMB36E2/CLKARDCLK  n/a            1.569         2.500       0.931      RAMB36_X0Y0  u_ram/CLKARDCLK
Min Period        n/a     FDRE/C              n/a            0.550         2.500       1.950      SLICE_X1Y1   q_reg[0]/C
Low Pulse Width   Slow    RAMD32/CLK          n/a            0.573         1.250       0.677      SLICE_X2Y2   u_mem/RAMA/CLK
High Pulse Width  Fast    FDRE/C              n/a            0.275         1.250       0.975      SLICE_X1Y1   q_reg[0]/C
"""


def test_pulse_min_period_reads_the_check_list():
    # the block RAM needs 1.569 ns; the LUT RAM needs a low pulse of 0.573 ns, so 1.146 ns
    assert pr.pulse_min_period(PULSE_CHECKS) == pytest.approx(1.569)
    lutram_only = "\n".join(line for line in PULSE_CHECKS.splitlines() if "RAMB36" not in line) + "\n"
    assert pr.pulse_min_period(lutram_only) == pytest.approx(1.146)
    assert pr.pulse_min_period("no checks here\n") == 0.0


@pytest.mark.parametrize("wns, min_period, buffer_mhz, expect", [
    (1.9, 1.569, None, 1000 / 1.569),      # block RAM clock pin limits a short logic path
    (1.9, 1.146, 775.0, 775.0),            # then the clock buffer does
    (0.5, 1.569, 775.0, 500.0),            # the logic is the slowest: neither cap is active
    (1.9, None, 775.0, 775.0),             # no check list and no slack: buffer only
])
def test_vivado_fmax_caps(wns, min_period, buffer_mhz, expect):
    assert pr.vivado_fmax(2.5, wns, None, min_period, buffer_mhz) == pytest.approx(expect)


def test_vivado_uses_the_check_list_and_the_buffer_of_the_part(fixtures, tmp_path):
    d = tmp_path / "v"
    d.mkdir()
    src = fixtures / "runs" / "epsilon" / "vivado"
    for name in ("summary.txt", "util.rpt"):
        (d / name).write_text((src / name).read_text())
    (d / "timing.rpt").write_text((src / "timing.rpt").read_text() + "\n" + PULSE_CHECKS)
    r = pr.vivado(str(d))
    # The slack alone gave 625 MHz (see above). The check list gives 1 / 1.569 ns = 637.3 MHz.
    assert r["min_period_ns"] == pytest.approx(1.569) and r["clock_buffer_fmax_mhz"] == 775.0
    assert r["fmax_mhz"] == 637.3
    (d / "summary.txt").write_text((src / "summary.txt").read_text().replace("xczu7ev-ffvc1156-2-e", "other-part"))
    assert pr.vivado(str(d))["clock_buffer_fmax_mhz"] == ""


def test_vivado_empty_wns_gives_no_fmax(fixtures, tmp_path):
    d = tmp_path / "v"
    d.mkdir()
    (d / "summary.txt").write_text("part p\nclock_ns 2.5\nwns_ns \nversion 1\n")
    (d / "util.rpt").write_text("| CLB LUTs | 4 | 0 | 0 | 10 | 1 |\n")
    r = pr.vivado(str(d))
    assert r["wns_ns"] is None and r["fmax_mhz"] == "" and r["lut"] == 4


def test_util_row_reads_7_series_names_and_fractions():
    text = "| Slice LUTs | 12 | 0 |\n| Block RAM Tile | 1.5 | 0 |\n| DSPs | 3 | 0 |\n"
    assert pr.util_row(text, "CLB LUTs") == 0
    assert pr.util_row(text, "Slice LUTs") == 12
    assert pr.util_row(text, "Block RAM Tile") == 1                 # whole numbers by default
    assert pr.util_row(text, "Block RAM Tile", frac=True) == 1.5
    assert pr.util_row(text, "DSPs", frac=True) == 3


# ---------------------------------------------------------------- Quartus
def test_quartus_complete(fixtures):
    r = pr.quartus(str(fixtures / "runs" / "alpha" / "quartus"))
    assert r == {
        "part": "A3CZ999XX00XX0S", "tool": "Quartus Pro 99.1.0 Build 1", "clock_ns": 2.5,
        "alm": 611, "ff": 2050, "ram_blocks": 0, "ram_bits": 0, "dsp": 2,
        "fmax_mhz": 410.5, "restricted_fmax_mhz": 400.0,
    }


def test_quartus_thousands_separators_and_missing_fmax(fixtures):
    r = pr.quartus(str(fixtures / "runs" / "delta" / "quartus"))
    assert (r["alm"], r["ff"], r["ram_blocks"], r["ram_bits"]) == (1077, 990, 52, 1048576)
    assert r["fmax_mhz"] == "" and r["restricted_fmax_mhz"] == ""
    assert r["clock_ns"] == 2.0


def test_quartus_failed_run_is_left_out(fixtures, tmp_path):
    assert pr.quartus(str(fixtures / "runs" / "gamma" / "quartus")) is None
    assert pr.quartus(str(tmp_path / "missing")) is None


# ---------------------------------------------------------------- hierarchy
def test_hier_paths_and_depth(fixtures):
    d = str(fixtures / "runs" / "alpha" / "vivado")
    got = pr.vivado_hier(d, depth=2)
    assert got == [
        {"instance": "blk", "lut": 1234, "ff": 2048, "bram": 1.5, "dsp": 2},
        {"instance": "blk/(blk)", "lut": 200, "ff": 300, "bram": 0, "dsp": 0},
        {"instance": "blk/u_core", "lut": 1000, "ff": 1700, "bram": 1.5, "dsp": 2},
        {"instance": "blk/u_core/(u_core)", "lut": 600, "ff": 1200, "bram": 0.5, "dsp": 0},
        {"instance": "blk/u_core/u_mul", "lut": 400, "ff": 500, "bram": 1, "dsp": 2},
        {"instance": "blk/u_out", "lut": 34, "ff": 48, "bram": 0, "dsp": 0},
    ]
    assert [r["instance"] for r in pr.vivado_hier(d, depth=0)] == ["blk"]
    assert [r["instance"] for r in pr.vivado_hier(d, depth=1)] == [
        "blk", "blk/(blk)", "blk/u_core", "blk/u_out"]
    deep = pr.vivado_hier(d, depth=9)
    assert len(deep) == 7 and deep[5]["instance"] == "blk/u_core/u_mul/u_stage"
    assert deep[5]["dsp"] == 1


def test_hier_without_optional_columns(fixtures, tmp_path):
    got = pr.vivado_hier(str(fixtures / "runs" / "beta" / "vivado"))
    assert got == [{"instance": "blk", "lut": 310, "ff": 422, "bram": 0.5, "dsp": 0}]
    assert pr.vivado_hier(str(tmp_path)) == []


# ---------------------------------------------------------------- command line
def test_main_writes_the_template_csv_columns(fixtures, tmp_path, capsys):
    pr.main([str(fixtures / "runs"), str(tmp_path)])
    viv = rows(tmp_path / "ppa_vivado.csv")
    qua = rows(tmp_path / "ppa_quartus.csv")
    assert list(viv[0].keys()) == VIVADO_COLUMNS
    assert list(qua[0].keys()) == QUARTUS_COLUMNS
    assert [r["config"] for r in viv] == ["alpha", "beta", "epsilon"]       # gamma failed
    assert [r["config"] for r in qua] == ["alpha", "delta"]                 # gamma failed
    assert viv[1]["bram"] == "0.5" and viv[0]["bram"] == "0" and viv[2]["bram"] == "2"
    assert viv[0]["fmax_mhz"] == "500.0" and viv[0]["clock_ns"] == "2.5"
    assert not (tmp_path / "ppa_vivado_hier.csv").exists()                  # only with --hier
    err = capsys.readouterr().err
    assert "vivado: gamma has no usable reports" in err
    assert "quartus: gamma has no usable reports" in err
    assert b"\r\n" not in (tmp_path / "ppa_vivado.csv").read_bytes()


def test_main_hier(fixtures, tmp_path):
    pr.main([str(fixtures / "runs"), str(tmp_path), "--hier"])
    hier = rows(tmp_path / "ppa_vivado_hier.csv")
    assert list(hier[0].keys()) == HIER_COLUMNS
    assert [(r["config"], r["instance"]) for r in hier] == [
        ("alpha", "blk"), ("alpha", "blk/(blk)"), ("alpha", "blk/u_core"),
        ("alpha", "blk/u_core/(u_core)"), ("alpha", "blk/u_core/u_mul"), ("alpha", "blk/u_out"),
        ("beta", "blk")]
    assert hier[0] == {"config": "alpha", "instance": "blk", "lut": "1234", "ff": "2048",
                       "bram": "1.5", "dsp": "2"}
    # The default CSV is the same with and without --hier.
    plain = tmp_path / "plain"
    pr.main([str(fixtures / "runs"), str(plain)])
    assert (plain / "ppa_vivado.csv").read_bytes() == (tmp_path / "ppa_vivado.csv").read_bytes()

    pr.main([str(fixtures / "runs"), str(tmp_path), "--hier", "--hier-depth", "0"])
    assert [r["instance"] for r in rows(tmp_path / "ppa_vivado_hier.csv")] == ["blk", "blk"]


def test_main_rejects_a_missing_run_folder(tmp_path):
    with pytest.raises(SystemExit):
        pr.main([str(tmp_path / "nope"), str(tmp_path)])
