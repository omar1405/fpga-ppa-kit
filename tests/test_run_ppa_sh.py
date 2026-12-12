"""ppa/vcad/run_ppa.sh end to end, with stand-ins for the vendor tools.

Two small scripts named `vivado` and `quartus_sh` are put first on PATH. They
do what the Tcl scripts would leave behind: they copy hand-written report
excerpts into the run folder and write summary.txt from the PPA_* environment
variables. The test then checks the plumbing of the shell script: one run per
config and tool, the parsed CSV files, restart behaviour and input checks.
"""
import csv
import os
import shutil
import stat
import subprocess
import sys

import pytest

VIVADO_STUB = """#!/bin/sh
# Stand-in for vivado: leave the reports of a finished run in the current folder.
[ "$PPA_TOP" = "fails" ] && exit 3
cp "$STUB_REPORTS/alpha/vivado/"*.rpt .
{
  echo "part $VIVADO_PART"
  echo "clock_ns $PPA_CLK"
  echo "wns_ns 0.500"
  echo "version 0000.0"
} > summary.txt
echo "$PPA_NAME $PPA_TOP $PPA_CLK [$PPA_PARAMS] $PPA_FILES" > seen.txt
"""

QUARTUS_STUB = """#!/bin/sh
# Stand-in for quartus_sh: leave the reports of a finished compile.
[ "$PPA_TOP" = "fails" ] && exit 3
cp "$STUB_REPORTS/alpha/quartus/ppa_blk.fit.summary" "ppa_$PPA_TOP.fit.summary"
cp "$STUB_REPORTS/alpha/quartus/ppa_blk.sta.rpt" "ppa_$PPA_TOP.sta.rpt"
{
  echo "part STUBPART"
  echo "clock_ns $PPA_CLK"
  echo "ok 1"
} > summary.txt
"""


def find_bash():
    bash = shutil.which("bash")
    if not bash:
        return None
    if sys.platform == "win32" and "system32" in bash.lower():
        return None                      # the WSL launcher, not a POSIX shell for this tree
    return bash


BASH = find_bash()
pytestmark = pytest.mark.skipif(BASH is None, reason="needs a POSIX bash")


def rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


@pytest.fixture
def env(tmp_path, root, fixtures):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, text in (("vivado", VIVADO_STUB), ("quartus_sh", QUARTUS_STUB)):
        p = bin_dir / name
        p.write_text(text, newline="\n")
        p.chmod(p.stat().st_mode | stat.S_IEXEC)
    if not shutil.which("python3"):      # the script calls python3 for the parser
        shim = bin_dir / "python3"
        shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', newline="\n")
        shim.chmod(shim.stat().st_mode | stat.S_IEXEC)
    (tmp_path / "configs.txt").write_text(
        "# NAME TOP CLK_NS PARAMS\n"
        "one sync_fifo 2.5 DW=8,DEPTH=16\r\n"            # Windows line end
        "two adder_tree 2.0 -\n"
        "short adder_tree 2.0\n"                          # three fields: skipped
        "broken fails 2.5 -")                             # tool fails; no final newline
    e = dict(os.environ)
    e.update({
        "PATH": str(bin_dir) + os.pathsep + e["PATH"],
        "STUB_REPORTS": (fixtures / "runs").as_posix(),
        "VIVADO_CSH": "/nonexistent/vivado.csh",          # no launcher: tools come from PATH
        "QUARTUS_CSH": "/nonexistent/quartus.csh",
        "PPA_CONFIGS": (tmp_path / "configs.txt").as_posix(),
        "PPA_RUNS": (tmp_path / "runs").as_posix(),
        "PPA_RESULTS": (tmp_path / "results").as_posix(),
    })
    e.pop("FORCE", None)
    e.pop("VIVADO_PART", None)
    return e, tmp_path, root


def run(env, root, *tools):
    return subprocess.run([BASH, (root / "ppa" / "vcad" / "run_ppa.sh").as_posix(), *tools],
                          env=env, capture_output=True, text=True, cwd=root)


def test_both_tools_all_configs(env):
    e, tmp, root = env
    p = run(e, root)
    assert p.returncode == 0, p.stdout + p.stderr
    status = (tmp / "runs" / "STATUS").read_text()
    assert "FINISHED" in status and "parsed" in status
    assert "skip 'short'" in status and "4 fields" in status
    for name in ("one", "two"):
        for tool in ("vivado", "quartus"):
            d = tmp / "runs" / name / tool
            assert (d / "DONE").is_file() and (d / "EXIT").read_text().strip() == "0"
    assert (tmp / "runs" / "broken" / "vivado" / "EXIT").read_text().strip() == "3"
    assert not (tmp / "runs" / "broken" / "vivado" / "DONE").exists()
    assert "end   broken vivado rc=3" in status

    viv = rows(tmp / "results" / "ppa_vivado.csv")
    assert [(r["config"], r["clock_ns"], r["part"]) for r in viv] == [
        ("one", "2.5", "xczu7ev-ffvc1156-2-e"), ("two", "2.0", "xczu7ev-ffvc1156-2-e")]
    assert viv[0]["fmax_mhz"] == "500.0" and viv[1]["fmax_mhz"] == "666.7"
    qua = rows(tmp / "results" / "ppa_quartus.csv")
    assert [(r["config"], r["clock_ns"], r["alm"]) for r in qua] == [
        ("one", "2.5", "611"), ("two", "2.0", "611")]
    hier = rows(tmp / "results" / "ppa_vivado_hier.csv")
    assert {r["config"] for r in hier} == {"one", "two"} and len(hier) == 12

    # The tool saw the config fields and the absolute paths of the listed RTL files.
    seen = (tmp / "runs" / "one" / "vivado" / "seen.txt").read_text()
    assert seen.startswith("one sync_fifo 2.5 [DW=8,DEPTH=16] ")
    assert seen.count("examples/") == 4 and "skid_buffer.v" in seen
    assert "two adder_tree 2.0 [] " in (tmp / "runs" / "two" / "vivado" / "seen.txt").read_text()


def test_restart_skips_finished_runs_and_force_reruns(env):
    e, tmp, root = env
    assert run(e, root, "vivado").returncode == 0
    assert not (tmp / "runs" / "one" / "quartus").exists()          # only the named tool ran
    marker = tmp / "runs" / "one" / "vivado" / "marker"
    marker.write_text("kept")
    assert run(e, root, "vivado").returncode == 0
    status = (tmp / "runs" / "STATUS").read_text()
    assert "skip one vivado (done)" in status and marker.exists()
    assert status.count("start broken vivado") == 2                  # failed runs are retried
    assert run(dict(e, FORCE="1"), root, "vivado").returncode == 0
    assert not marker.exists()                                       # the run folder was rebuilt


def test_hierarchy_depth_and_part_override(env):
    e, tmp, root = env
    assert run(dict(e, PPA_HIER_DEPTH="0", VIVADO_PART="xcstub"), root, "vivado").returncode == 0
    hier = rows(tmp / "results" / "ppa_vivado_hier.csv")
    assert [r["instance"] for r in hier] == ["blk", "blk"]
    assert rows(tmp / "results" / "ppa_vivado.csv")[0]["part"] == "xcstub"


def test_bad_inputs_stop_before_any_run(env):
    e, tmp, root = env
    p = run(e, root, "vivado", "dc")
    assert p.returncode == 2 and "unknown tool 'dc'" in p.stderr
    p = run(dict(e, PPA_CONFIGS="/nonexistent/configs.txt"), root)
    assert p.returncode == 2 and "missing" in p.stderr
    bad = tmp / "files.txt"
    bad.write_text("examples/sync_fifo/rtl/sync_fifo.v\nrtl/not_there.v\n")
    p = run(dict(e, PPA_FILES_LIST=bad.as_posix()), root)
    assert p.returncode == 2 and "not_there.v, which does not exist" in p.stderr
    assert not (tmp / "runs").exists() or not any((tmp / "runs").glob("*/vivado"))
