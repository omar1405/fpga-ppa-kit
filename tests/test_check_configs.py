"""scripts/check_configs.py and the config lists of this repository."""
import pytest

import check_configs as cc
import run_yosys

EXAMPLES = ["pipelined_multiplier", "sync_fifo", "adder_tree"]

RTL = """
// a comment with module fake (input clk); endmodule in it
module blk #(
    parameter W = 8,
    parameter [3:0] MODE = 4'd2, DEPTH = $clog2(W * (2 + 1)),   /* two in one */
    localparam HIDDEN = 1
) (
    input  wire         clk,
    input  wire         rst,
    output reg  [W-1:0] q
);
endmodule

module old_style (clk, d, q);
    parameter N = 4, M = f(g(1), 2);
    input clk;
    input  [N-1:0] d;
    output [N-1:0] q;
endmodule

module no_clock (input wire clock, output wire y);
endmodule
"""


def test_modules_ansi_and_non_ansi():
    mods = cc.modules(RTL)
    assert sorted(mods) == ["blk", "no_clock", "old_style"]
    assert mods["blk"] == {"params": {"W", "MODE", "DEPTH"}, "ports": {"clk", "rst", "q"}}
    assert mods["old_style"] == {"params": {"N", "M"}, "ports": {"clk", "d", "q"}}
    assert mods["no_clock"]["ports"] == {"clock", "y"}


@pytest.fixture
def proj(tmp_path):
    (tmp_path / "rtl").mkdir()
    (tmp_path / "rtl" / "blk.v").write_text(RTL)
    (tmp_path / "files.txt").write_text("# files\nrtl/blk.v\n")
    return tmp_path


def problems(proj, configs):
    (proj / "configs.txt").write_text(configs)
    return cc.check(proj, proj / "files.txt", proj / "configs.txt")


def test_consistent_list_has_no_problems(proj):
    assert problems(proj, "# NAME TOP CLK_NS PARAMS\n"
                          "a blk 2.5 W=16,MODE=3\nb blk 2.0 -\nc old_style 2.5 N=8,M=1\n") == []


@pytest.mark.parametrize("line, message", [
    ("a blk 2.5", "3 fields"),
    ("a blk 2.5 - x", "5 fields"),
    ("a blk zero -", "not a positive number"),
    ("a blk -1 -", "not a positive number"),
    ("a/b blk 2.5 -", "usable as a folder name"),
    ("a missing 2.5 -", "top module missing is not defined"),
    ("a no_clock 2.5 -", "has no port named clk"),
    ("a blk 2.5 WIDTH=8", "blk has no parameter WIDTH"),
    ("a blk 2.5 HIDDEN=2", "blk has no parameter HIDDEN"),     # a localparam cannot be set
    ("a blk 2.5 W", "not NAME=VALUE"),
    ("a blk 2.5 W=", "parameter W has no value"),
    ("a blk 2.5 -\na blk 2.0 -", "name used twice"),
])
def test_each_problem_is_found(proj, line, message):
    found = problems(proj, line + "\n")
    assert any(message in p for p in found), found


def test_missing_file_and_empty_list(proj):
    (proj / "files.txt").write_text("rtl/blk.v\nrtl/gone.v\n")
    found = problems(proj, "")
    assert any("rtl/gone.v does not exist" in p for p in found)
    assert any("no configurations" in p for p in found)


def test_command_line(proj, capsys):
    (proj / "configs.txt").write_text("a blk 2.5 W=16\n")
    args = ["--root", str(proj), "--files", str(proj / "files.txt"),
            "--configs", str(proj / "configs.txt")]
    assert cc.main(args) == 0
    (proj / "configs.txt").write_text("a blk 2.5 X=16\n")
    assert cc.main(args) == 1
    assert "no parameter X" in capsys.readouterr().err
    assert cc.main(["--root", str(proj / "nowhere")]) == 2


# ---------------------------------------------------------------- this repository
def test_repo_config_list_is_consistent(root):
    assert cc.check(root, root / "ppa" / "files.txt", root / "ppa" / "configs.txt") == []


@pytest.mark.parametrize("ex", EXAMPLES)
def test_example_config_lists_are_consistent(root, ex):
    d = root / "examples" / ex
    assert cc.check(root, d / "files.txt", d / "configs.txt") == []


def test_repo_list_is_the_examples_put_together(root):
    """ppa/configs.txt holds the configurations of the three examples, in
    order, and ppa/files.txt holds their RTL files."""
    repo = run_yosys.read_configs(root / "ppa" / "configs.txt")
    parts, files = [], []
    for ex in EXAMPLES:
        parts += run_yosys.read_configs(root / "examples" / ex / "configs.txt")
        files += run_yosys.read_list(root / "examples" / ex / "files.txt")
    assert repo == parts
    assert 6 <= len(repo) <= 9
    assert all(2.0 <= clk <= 2.5 for _n, _t, clk, _p in repo)
    assert set(run_yosys.read_list(root / "ppa" / "files.txt")) == set(files)
