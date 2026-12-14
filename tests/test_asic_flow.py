"""ppa/asic: cell models, random testbench, report parser and the run script.

The run script is tested end to end with stand-ins for genus and innovus. The
"routed" netlist is a small hand-written one, and the simulation between the
two Innovus steps is real.
"""
import csv
import importlib.util
import os
import pathlib
import shutil
import stat
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "ppa" / "asic" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


lib2v, random_tb, parse_asic = load("lib2v"), load("random_tb"), load("parse_asic")

LIBERTY = """library ("tiny") {
  /* a table the reader has to skip */
  lu_table_template ("t") { variable_1 : "x"; index_1("1, 2"); }
  cell ("nand2") {
    pin ("A") { direction : "input"; }
    pin ("B") { direction : "input"; }
    pin ("Y") {
      direction : "output";
      function : "(!A) | (!B)";
      timing () { related_pin : "A"; timing_type : "combinational"; }
      timing () {
        related_pin : "B";
        cell_rise ("t") { values("0.1, 0.2", \\
                                 "0.3, 0.4"); }
      }
    }
  }
  cell ("dffr") {
    ff ("IQ","IQ_N") { clocked_on : "CLK"; next_state : "D"; clear : "!RESET_B"; }
    pin ("CLK") { clock : "true"; direction : "input"; }
    pin ("D") { direction : "input"; }
    pin ("RESET_B") { direction : "input"; }
    pin ("Q") {
      direction : "output"; function : "IQ";
      timing () { related_pin : "CLK"; timing_type : "rising_edge"; }
    }
  }
  cell ("icg") {
    clock_gating_integrated_cell : "latch_posedge";
    statetable ("CLK GATE","M0") { table : "L L : - : L"; }
    pin ("CLK") { clock_gate_clock_pin : "true"; direction : "input"; }
    pin ("GATE") { clock_gate_enable_pin : "true"; direction : "input"; }
    pin ("GCLK") { clock_gate_out_pin : "true"; direction : "output"; state_function : "(CLK&M0)"; }
  }
  cell ("tap") { area : 1.0; }
}
"""

# A 2-bit register with an enable, as a place and route tool would write it.
NETLIST = """module block (
\tclk,
\trst,
\ten,
\td,
\tq);
   input clk;
   input rst;
   input en;
   input [1:0] d;
   output [1:0] q;
   wire gclk, rst_n;
   nand2 u_inv (.A(rst), .B(rst), .Y(rst_n));
   icg u_icg (.CLK(clk), .GATE(en), .GCLK(gclk));
   dffr \\q_reg[0] (.CLK(gclk), .D(d[0]), .RESET_B(rst_n), .Q(q[0]));
   dffr \\q_reg[1] (.CLK(gclk), .D(d[1]), .RESET_B(rst_n), .Q(q[1]));
endmodule
"""
SDF = """(DELAYFILE (SDFVERSION "3.0") (DESIGN "block") (TIMESCALE 1ns)
  (CELL (CELLTYPE "nand2") (INSTANCE u_inv)
    (DELAY (ABSOLUTE (IOPATH A Y (0.25::0.25) (0.25::0.25)) (IOPATH B Y (0.25::0.25) (0.25::0.25))))))
"""
POWER = """*\tPower Units = 1mW
Total Power
Total Internal Power:        0.60000000 \t   75.0%
Total Switching Power:       0.20000000 \t   25.0%
Total Leakage Power:         0.00000200 \t    0.0%
Total Power:                 0.80000200
Group                           Internal   Switching     Leakage       Total  Percentage
Sequential                        0.3082     0.04432   1.368e-06      0.3525       45.33
Clock (Combinational)           0.006989     0.01308   4.154e-09     0.02007        2.58
Clock (Sequential)                0.1961     0.03945   2.677e-07      0.2355       30.29
"""

needs_icarus = pytest.mark.skipif(not shutil.which("iverilog"), reason="needs Icarus Verilog")


@pytest.fixture
def cells(tmp_path):
    (tmp_path / "tiny.lib").write_text(LIBERTY)
    assert lib2v.main(["", str(tmp_path / "tiny.lib"), str(tmp_path / "cells.v")]) == 0
    return tmp_path / "cells.v"


def test_expressions():
    assert lib2v.expression("(!A) | (!B)") == "(~A) | (~B)"
    assert lib2v.expression("A' + B*C") == "~A | B&C"
    assert lib2v.expression("A B") == "A & B"
    assert lib2v.edge("!CLK_N") == "negedge CLK_N" and lib2v.edge("(CLK)") == "posedge CLK"


def test_cell_models(cells):
    text = cells.read_text()
    assert "assign Y = (~A) | (~B);" in text and "(B => Y) = 0;" in text
    assert "always @(posedge CLK or posedge async0) if (async0) IQ <= 1'b0; else IQ <= D;" in text
    assert "if (!CLK) held = GATE;" in text and "assign GCLK = CLK & held;" in text
    assert "module tap ();" in text


def test_unbalanced_library_is_an_error(tmp_path):
    (tmp_path / "bad.lib").write_text('library (x) {\n cell (y) {\n')
    with pytest.raises(ValueError, match="not closed"):
        lib2v.read_liberty(tmp_path / "bad.lib")


def test_random_testbench():
    assert random_tb.ports(NETLIST, "block") == [
        ("input", 0, 0, "clk"), ("input", 0, 0, "rst"), ("input", 0, 0, "en"),
        ("input", 1, 0, "d"), ("output", 1, 0, "q")]
    text = random_tb.testbench(NETLIST, "block", 4.0, 100)
    assert "rst = 1'b1;" in text and "#32 rst = 1'b0;" in text and "forever #2 clk" in text
    low = random_tb.testbench(NETLIST.replace("rst", "rst_n"), "block", 4.0, 100)
    assert "rst_n = 1'b0;" in low and "#32 rst_n = 1'b1;" in low
    with pytest.raises(ValueError, match="not in the netlist"):
        random_tb.ports(NETLIST, "other")
    with pytest.raises(ValueError, match="no clk"):
        random_tb.testbench(NETLIST.replace("clk", "ck"), "block", 4.0, 100)


@needs_icarus
def test_netlist_simulation_follows_the_enable(cells, tmp_path):
    (tmp_path / "route.v").write_text(NETLIST)
    (tmp_path / "check.v").write_text("""`timescale 1ns/1ps
module check;
  reg clk = 0, rst = 1, en = 0; reg [1:0] d = 3; wire [1:0] q;
  block dut (.clk(clk), .rst(rst), .en(en), .d(d), .q(q));
  always #2 clk = ~clk;
  initial begin
    #9 if (q !== 0) $display("BAD reset"); rst = 0;
    #8 if (q !== 0) $display("BAD gated");  en = 1;
    #4 if (q !== 3) $display("BAD enabled"); en = 0; d = 1;
    #8 if (q !== 3) $display("BAD held"); else $display("DONE");
    $finish;
  end
endmodule
""")
    subprocess.run(["iverilog", "-g2005", "-gspecify", "-o", "c.vvp", "cells.v", "route.v", "check.v"],
                   cwd=tmp_path, check=True)
    out = subprocess.run(["vvp", "-n", "c.vvp"], cwd=tmp_path, capture_output=True, text=True).stdout
    assert "DONE" in out and "BAD" not in out


def test_parse_power_and_connectivity(tmp_path):
    values = parse_asic.power(POWER)
    assert values == {"power_mw": "0.8", "internal_mw": "0.6", "switching_mw": "0.2",
                      "leakage_mw": "2e-06", "clock_mw": "0.2556"}
    assert parse_asic.power(POWER.replace("1mW", "1uW"))["power_mw"] == "0.0008"
    assert parse_asic.power("") == {}
    assert parse_asic.drc_count("No DRC violations were found") == "0"
    assert parse_asic.drc_count("  Total Violations : 12 Viols.") == "12"
    assert parse_asic.drc_count("") == ""


GENUS = """#!/bin/sh
[ "$PPA_TOP" = fails ] && exit 0        # genus ends with 0 after a Tcl error
grep -q licon1 tech.lef || exit 4
cp "$STUB/route.v" synth.v
"""
INNOVUS = """#!/bin/sh
case "$*" in
  *power.tcl*) [ -s activity.vcd ] || exit 5
               echo "Total annotation coverage for all files of type VCD: 9/9 = 100%"
               cp "$STUB/power.rpt" . ;;
  *) cp "$STUB/route.v" "$STUB/route.sdf" .
     printf 'Net VGND: has regular routing with opens\\nNet n5: has an open\\nNet n5: again\\n' > connectivity.rpt
     echo "No DRC violations were found" > drc.rpt
     printf 'Hinst Name  Module Name  Inst Count  Total Area\\n------\\nblock      4   61.306\\n' > area.rpt
     printf 'clock_ns %s\\nsetup_slack_ns 1.5\\nhold_slack_ns 0.1\\ncore_area_um2 90.0\\n' "$PPA_CLK" > summary.txt ;;
esac
"""


@needs_icarus
def test_run_script(tmp_path):
    bash = shutil.which("bash")
    if not bash or (sys.platform == "win32" and "system32" in bash.lower()):
        pytest.skip("needs a POSIX bash")
    tools, stub, sky = tmp_path / "bin", tmp_path / "stub", tmp_path / "sky"
    for folder in (tools, stub, sky / "lef", sky / "lib"):
        folder.mkdir(parents=True)
    scripts = [("genus", GENUS), ("innovus", INNOVUS)]
    if not shutil.which("python3"):
        scripts.append(("python3", f'#!/bin/sh\nexec "{sys.executable}" "$@"\n'))
    for name, text in scripts:
        path = tools / name
        path.write_text(text, newline="\n")
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
    (stub / "route.v").write_text(NETLIST)
    (stub / "route.sdf").write_text(SDF)
    (stub / "power.rpt").write_text(POWER)
    (sky / "lef" / "sky130_fd_sc_hd.tlef").write_text("LAYER li1\nEND li1\n", newline="\r\n")
    (sky / "lef" / "sky130_fd_sc_hd_merged.lef").write_text("")
    (sky / "lib" / "sky130_fd_sc_hd__tt_025C_1v80.lib").write_text(LIBERTY)
    (tmp_path / "configs.txt").write_text("one block 4.0 -\nbad fails 4.0 -\n")
    env = dict(os.environ, PATH=str(tools) + os.pathsep + os.environ["PATH"], STUB=stub.as_posix(),
               DDI_CSH="/nonexistent", SKY130_DIR=sky.as_posix(), PPA_RUNS=(tmp_path / "runs").as_posix(),
               PPA_CONFIGS=(tmp_path / "configs.txt").as_posix(), PPA_RESULTS=(tmp_path / "results").as_posix())
    command = [bash, (ROOT / "ppa" / "asic" / "run_asic.sh").as_posix()]
    first = subprocess.run(command, env=env, capture_output=True, text=True, cwd=ROOT)
    assert first.returncode == 1, first.stdout + first.stderr          # "bad" has no netlist
    assert "end   one rc=0" in first.stdout and "end   bad rc=1" in first.stdout
    with open(tmp_path / "results" / "ppa_sky130.csv", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1
    expected = dict(config="one", clock_ns="4.0", setup_slack_ns="1.5", cells="4", cell_area_um2="61.306",
                    drc="0", signal_opens="1", power_mw="0.8", activity="simulation", annotated_pct="100")
    assert {key: rows[0][key] for key in expected} == expected
    again = subprocess.run(command + ["one"], env=env, capture_output=True, text=True, cwd=ROOT)
    assert again.returncode == 0 and "skip one (done)" in again.stdout


def test_block_table(tmp_path):
    folder = tmp_path / "cfg" / "asic"
    folder.mkdir(parents=True)
    (folder / "area.rpt").write_text(
        "Hinst Name  Module Name  Inst Count  Total Area\n-----\n"
        "top                  90   900.000\n"
        "  u_a    block_a     50   500.250\n"
        "    u_a/RC_CG_HIER_INST0 RC_CG_MOD 2 22.522\n"
        "  u_a/u_long_name  block_b  40  399.750\n")
    (folder / "power.rpt").write_text(
        "*\tPower Units = 1mW\n\nVPWR   1.8   1.0   0.5   0.0   1.5   100\n\n"
        "Hierarchy                       Internal   Switching     Leakage       Total  Percentage \n"
        "------\n"
        "u_a                  1.25       0.25   1.0e-06        1.5       75.0 \n"
        "u_a/u_long_name\n"
        "                     0.25       0.25   1.0e-06        0.5       25.0 \n")
    assert parse_asic.block_rows(folder) == [
        {"config": "cfg", "block": "u_a", "cells": "50", "cell_area_um2": "500.250", "power_mw": "1.5"},
        {"config": "cfg", "block": "u_a/u_long_name", "cells": "40", "cell_area_um2": "399.750", "power_mw": "0.5"}]


def test_macro_delays_are_dropped_from_the_sdf(tmp_path):
    script = (ROOT / "ppa" / "asic" / "run_asic.sh").read_text()
    function = script[script.index("drop_macro_delays() {"):script.index("simulate() {")]
    cell = '  (CELL\n    (CELLTYPE "{0}")\n    (INSTANCE u_{0})\n      (DELAY (ABSOLUTE\n        {1}\n      ))\n  )\n'
    plain, macro = cell.format("inv", "(IOPATH A Y (0.1) (0.1))"), cell.format("ram", "(IOPATH clk q (RETAIN (3.0)) (3.1))")
    (tmp_path / "route.sdf").write_text(f"(DELAYFILE\n{plain}{macro}{plain})\n", newline="\n")
    (tmp_path / "drop.sh").write_text(function + "\ndrop_macro_delays route.sdf\n", newline="\n")
    subprocess.run(["bash", "drop.sh"], cwd=tmp_path, check=True)
    assert (tmp_path / "route.sdf").read_text() == f"(DELAYFILE\n{plain}{plain})\n"
