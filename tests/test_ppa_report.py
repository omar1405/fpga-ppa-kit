"""scripts/ppa_report.py: README table, Yosys estimate block and --check."""
import shutil

import pytest

import ppa_report

README = "# Demo\n\nText before.\n\n<!-- PPA-TABLE:BEGIN -->\nstale\n<!-- PPA-TABLE:END -->\n\nText after.\n"


@pytest.fixture
def repo(tmp_path, fixtures):
    """A scratch repository with a README, a config list and no results."""
    (tmp_path / "ppa" / "results").mkdir(parents=True)
    shutil.copy(fixtures / "report" / "configs.txt", tmp_path / "ppa" / "configs.txt")
    (tmp_path / "README.md").write_text(README, encoding="utf-8", newline="\n")
    old = ppa_report.ROOT
    ppa_report.set_root(tmp_path)
    yield tmp_path
    ppa_report.set_root(old)


def add(repo, fixtures, *tools):
    for t in tools:
        shutil.copy(fixtures / "report" / f"ppa_{t}.csv", repo / "ppa" / "results")


def expected(fixtures, name):
    return (fixtures / "report" / name).read_text(encoding="utf-8").rstrip("\n")


# The four expected tables were produced by the original template script, so
# these tests pin the vendor table format that other repositories rely on.
@pytest.mark.parametrize("tools, golden", [
    ((), "table_none.md"),
    (("vivado",), "table_vivado.md"),
    (("quartus",), "table_quartus.md"),
    (("vivado", "quartus"), "table_vivado_quartus.md"),
])
def test_vendor_table_matches_the_template(repo, fixtures, tools, golden):
    add(repo, fixtures, *tools)
    assert ppa_report.table() == expected(fixtures, golden)


def test_yosys_block_lists_only_configs_without_vendor_results(repo, fixtures):
    add(repo, fixtures, "vivado", "yosys")           # vivado has alpha and beta
    t = ppa_report.table()
    assert t.startswith(expected(fixtures, "table_vivado.md"))
    block = t[len(expected(fixtures, "table_vivado.md")):]
    assert "**Yosys estimate (pre-route).**" in block
    assert "| `gamma` | (defaults) | 80 (8 as RAM) | 2 / 10 / 20 / 0 / 0 / 40 | 95 | 3 | 1.0 | 0 |" in block
    assert "`alpha`" not in block and "`beta`" not in block
    assert "Yosys 0.99" in block and "synth_xilinx -family xcup" in block
    assert "estimates and not final PPA" in block


def test_yosys_block_counts_a_quartus_result_as_vendor_result(repo, fixtures):
    add(repo, fixtures, "quartus", "yosys")          # quartus has alpha and gamma
    block = ppa_report.table()[len(expected(fixtures, "table_quartus.md")):]
    assert "| `beta` | W=32 | 330 | 0 / 30 / 0 / 0 / 0 / 300 | 430 | 0 | 0.5 | 0 |" in block
    assert "`alpha`" not in block and "`gamma`" not in block


def test_yosys_block_with_no_vendor_results(repo, fixtures):
    add(repo, fixtures, "yosys")
    t = ppa_report.table()
    assert t.startswith(expected(fixtures, "table_none.md"))
    for name in ("alpha", "beta", "gamma"):
        assert t.count(f"| `{name}` |") == 2          # once as n/a, once as estimate
    assert "| `alpha` | W=8, D=16 | 1,300 (16 as RAM) | 1 / 200 / 300 / 400 / 83 / 300 | 2,100 | 12 | 0.0 | 2 |" in t


def test_yosys_block_disappears_when_every_config_has_vendor_results(repo, fixtures):
    add(repo, fixtures, "vivado", "quartus", "yosys")
    assert ppa_report.table() == expected(fixtures, "table_vivado_quartus.md")


def test_yosys_rows_for_unknown_configs_are_ignored(repo, fixtures):
    (repo / "ppa" / "results" / "ppa_yosys.csv").write_text(
        "config,tool,family,lut,lutram,ff,carry,bram,dsp\nother,Yosys 0.99,xcup,1,0,1,0,0,0\n")
    assert ppa_report.table() == expected(fixtures, "table_none.md")


def test_check_round_trip(repo, fixtures):
    add(repo, fixtures, "vivado", "yosys")
    with pytest.raises(SystemExit) as e:             # the README still holds the stale table
        ppa_report.main(["--check", "--root", str(repo)])
    assert "out of date" in str(e.value)

    ppa_report.main(["--root", str(repo)])           # write
    text = (repo / "README.md").read_text(encoding="utf-8")
    assert text.startswith("# Demo\n\nText before.\n\n<!-- PPA-TABLE:BEGIN -->\n| Config |")
    assert text.endswith("<!-- PPA-TABLE:END -->\n\nText after.\n")
    assert "stale" not in text
    assert b"\r\n" not in (repo / "README.md").read_bytes()
    ppa_report.main(["--check", "--root", str(repo)])    # in sync: returns without exiting

    first = text
    ppa_report.main(["--root", str(repo)])           # writing again changes nothing
    assert (repo / "README.md").read_text(encoding="utf-8") == first

    add(repo, fixtures, "quartus")                   # new results: out of date again
    with pytest.raises(SystemExit):
        ppa_report.main(["--check", "--root", str(repo)])


def test_plots(repo, fixtures):
    pytest.importorskip("matplotlib")
    ppa_report.main(["--root", str(repo)])           # nothing to plot
    assert not (repo / "docs" / "img" / "ppa.png").exists()
    assert not (repo / "docs" / "img" / "ppa_yosys.png").exists()
    add(repo, fixtures, "vivado", "quartus", "yosys")
    ppa_report.main(["--root", str(repo)])
    for name in ("ppa.png", "ppa_yosys.png"):
        data = (repo / "docs" / "img" / name).read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 5000


def test_readme_without_markers_is_an_error(repo):
    (repo / "README.md").write_text("# no markers\n")
    with pytest.raises(SystemExit) as e:
        ppa_report.main(["--root", str(repo)])
    assert "no PPA-TABLE markers" in str(e.value)


def test_this_repository_readme_is_in_sync(root):
    old = ppa_report.ROOT
    try:
        ppa_report.main(["--check", "--root", str(root)])
    finally:
        ppa_report.set_root(old)
