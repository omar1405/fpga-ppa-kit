"""ppa/yosys/run_yosys.py: list readers, script builder and `stat` parser."""
import sys

import pytest

import run_yosys as ry

EXPECT_CELLS = {
    "CARRY4": 6, "DSP48E2": 2, "FDCE": 3, "FDRE": 33, "FDSE": 2, "INV": 7, "LUT1": 1, "LUT2": 4,
    "LUT3": 1, "LUT4": 2, "LUT5": 3, "LUT6": 20, "MUXF7": 2, "MUXF8": 1, "RAM32M16": 1,
    "RAM64X1D": 3, "RAMB18E2": 3, "RAMB36E2": 2, "SRL16E": 4, "SRLC32E": 1,
}


@pytest.mark.parametrize("name", ["stat_old_layout.txt", "stat_new_layout.txt"])
def test_parse_stat_both_layouts(fixtures, name):
    cells = ry.parse_stat((fixtures / "yosys" / name).read_text(), "blk")
    cells.pop("$scopeinfo", None)
    assert cells == EXPECT_CELLS


@pytest.mark.parametrize("name", ["stat_old_layout_hier.txt", "stat_new_layout_hier.txt"])
def test_parse_stat_uses_hierarchy_totals(fixtures, name):
    cells = ry.parse_stat((fixtures / "yosys" / name).read_text(), "blk")
    assert {k: cells[k] for k in ("CARRY4", "FDRE", "LUT2", "LUT6")} == {
        "CARRY4": 6, "FDRE": 33, "LUT2": 18, "LUT6": 6}
    row = ry.summarise_xilinx(cells)
    assert (row["lut"], row["ff"], row["carry"]) == (24, 33, 3)


def test_parse_stat_picks_the_top_section():
    text = "=== a ===\n     LUT2      3\n\n=== b ===\n     LUT2      5\n"
    assert ry.parse_stat(text, "a") == {"LUT2": 3}
    assert ry.parse_stat(text, "b") == {"LUT2": 5}
    assert ry.parse_stat(text) == {"LUT2": 5}                # last section by default
    with pytest.raises(ValueError):
        ry.parse_stat("no sections here\n", "a")


def test_summarise_xilinx(fixtures):
    cells = ry.parse_stat((fixtures / "yosys" / "stat_new_layout.txt").read_text(), "blk")
    row = ry.summarise_xilinx(cells)
    assert row == {
        # lut1 includes the 7 inverters; lutram = RAM32M16 (8) + 3 x RAM64X1D (2) + 5 SRLs
        "lut": (8 + 4 + 1 + 2 + 3 + 20) + 19, "lutram": 19, "ff": 38,
        "carry": 3, "bram": 3.5, "dsp": 2,
        "lut1": 8, "lut2": 4, "lut3": 1, "lut4": 2, "lut5": 3, "lut6": 20,
        "muxf": 3, "srl": 5, "carry4": 6, "carry8": 0, "ramb18": 3, "ramb36": 2, "uram": 0,
    }
    assert list(row) == ry.XILINX_COLUMNS[3:]


def test_summarise_xilinx_units():
    assert ry.summarise_xilinx({"CARRY4": 5})["carry"] == 3          # rounds up to CARRY8 units
    assert ry.summarise_xilinx({"CARRY8": 4, "CARRY4": 2})["carry"] == 5
    assert ry.summarise_xilinx({"RAMB36E2": 2})["bram"] == 2
    assert isinstance(ry.summarise_xilinx({"RAMB36E2": 2})["bram"], int)
    assert ry.summarise_xilinx({"RAMB18E2": 1, "RAMB36E1": 1})["bram"] == 1.5
    assert ry.summarise_xilinx({"DSP48E1": 3, "URAM288": 2})["dsp"] == 3
    assert ry.summarise_xilinx({"DSP48E1": 3, "URAM288": 2})["uram"] == 2
    assert ry.summarise_xilinx({"FDRE": 1, "FDPE": 2, "FDCE_1": 3, "LDCE": 4, "FDX": 9})["ff"] == 10
    empty = ry.summarise_xilinx({})
    assert all(v == 0 for v in empty.values())


def test_summarise_alm(fixtures):
    cells = ry.parse_stat((fixtures / "yosys" / "stat_alm.txt").read_text(), "blk")
    row = ry.summarise_alm(cells)
    assert row == {"alut": 30, "alut_arith": 39, "ff": 64, "m10k": 2, "mlab": 5, "dsp": 3,
                   "alut2": 9, "alut3": 9, "alut4": 4, "alut5": 2, "alut6": 3, "alut_not": 3}
    assert list(row) == ry.ALM_COLUMNS[3:]


def test_read_configs(tmp_path):
    p = tmp_path / "configs.txt"
    p.write_text("# NAME TOP CLK_NS PARAMS\n\na top 2.5 -\nb top 2.0 W=8,D=16   # note\n")
    assert ry.read_configs(p) == [("a", "top", 2.5, []), ("b", "top", 2.0, [("W", "8"), ("D", "16")])]


@pytest.mark.parametrize("text, message", [
    ("a top 2.5\n", "expected NAME TOP CLK_NS PARAMS"),
    ("a top 2.5 - extra\n", "expected NAME TOP CLK_NS PARAMS"),
    ("a top fast -\n", "not a number"),
    ("a top 2.5 W8\n", "not NAME=VALUE"),
    ("a top 2.5 -\na top 2.0 -\n", "used twice"),
])
def test_read_configs_rejects_bad_lines(tmp_path, text, message):
    p = tmp_path / "configs.txt"
    p.write_text(text)
    with pytest.raises(ValueError, match=message):
        ry.read_configs(p)


def test_build_script(tmp_path):
    s = ry.build_script([tmp_path / "a.v", tmp_path / "b.sv"], "top", [("W", "8"), ("D", "16")],
                        "xilinx", "xcup", tmp_path / "stat.txt", ["-noiopad"])
    lines = s.splitlines()
    assert lines[0].startswith('read_verilog "') and lines[0].endswith('a.v"')
    assert lines[1].startswith('read_verilog -sv "')
    assert lines[2] == "chparam -set W 8 -set D 16 top"
    assert lines[3] == "synth_xilinx -family xcup -top top -flatten -noiopad"
    assert lines[4].startswith('tee -o "') and lines[4].endswith('stat.txt" stat')
    assert "\\" not in s                                    # forward slashes on every platform

    s = ry.build_script([tmp_path / "a.v"], "top", [], "alm", "cyclonev", tmp_path / "s.txt")
    assert "chparam" not in s
    assert "synth_intel_alm -family cyclonev -top top" in s


def test_main_reports_bad_inputs(tmp_path, capsys):
    (tmp_path / "files.txt").write_text("missing.v\n")
    (tmp_path / "configs.txt").write_text("a top 2.5 -\n")
    args = ["--root", str(tmp_path), "--files", str(tmp_path / "files.txt"),
            "--configs", str(tmp_path / "configs.txt"), "--out", str(tmp_path / "o.csv"),
            "--yosys", sys.executable]        # any program that exists: it is not started
    assert ry.main(args) == 2
    assert "missing RTL files" in capsys.readouterr().err
    assert ry.main(args[:-1] + ["no-such-yosys-binary"]) == 2
    assert "not found on PATH" in capsys.readouterr().err
    assert not (tmp_path / "o.csv").exists()
