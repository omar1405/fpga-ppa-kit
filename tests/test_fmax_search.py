"""scripts/fmax_search.py: tight-clock arithmetic and the bisection."""
import csv

import pytest

import fmax_search as fs


def test_tight_clock_arithmetic():
    assert fs.achieved_period(2.5, 0.5) == pytest.approx(2.0)
    assert fs.achieved_period(2.0, -0.25) == pytest.approx(2.25)
    assert fs.fmax_mhz(2.0, -0.25) == pytest.approx(444.444, abs=1e-3)
    # Pulse-width cap: the logic allows 0.6 ns, the clock network 1.6 ns.
    assert fs.achieved_period(2.5, 1.9, 0.9) == pytest.approx(1.6)
    assert fs.fmax_mhz(2.5, 1.9, 0.9) == pytest.approx(625.0)
    assert fs.fmax_mhz(2.5, 0.5, 0.7) == pytest.approx(500.0)      # cap not active
    with pytest.raises(ValueError):
        fs.achieved_period(2.5, 2.5)


def test_fmax_agrees_with_parse_reports():
    import parse_reports as pr
    for clk, wns, wpws in [(2.5, 0.5, 0.7), (2.0, -0.25, 0.458), (2.5, 1.9, 0.9), (3.0, -1.2, None)]:
        assert fs.fmax_mhz(clk, wns, wpws) == pytest.approx(pr.vivado_fmax(clk, wns, wpws))


def test_tightness():
    assert fs.tightness(2.5, 2.4) == "ok"
    assert fs.tightness(2.5, 2.8) == "ok"
    assert fs.tightness(5.0, 2.0) == "loose"
    assert fs.tightness(1.0, 2.0) == "overtight"


def test_variant_names():
    assert fs.variant_name("fifo_w32", 2.5) == "fifo_w32__t2500"
    assert fs.variant_name("a", 1.234) == "a__t1234"
    assert fs.split_name("fifo_w32__t2500") == ("fifo_w32", True)
    assert fs.split_name("fifo_w32") == ("fifo_w32", False)
    assert fs.split_name("odd__tname") == ("odd__tname", False)


def test_bracket():
    assert fs.bracket([(2.0, 2.3)]) == (2.0, None)
    assert fs.bracket([(3.0, 2.4)]) == (None, 3.0)
    assert fs.bracket([(2.0, 2.3), (3.0, 2.4), (2.5, 2.45), (2.2, 2.35)]) == (2.2, 2.5)
    # A failing run above the smallest passing period is noise, not a bound.
    assert fs.bracket([(2.0, 2.3), (2.4, 2.38), (2.6, 2.7)]) == (2.0, 2.4)
    assert fs.bracket([(2.5, 2.5)]) == (None, 2.5)          # zero slack meets timing


def test_next_period_rules():
    assert fs.next_period([]) is None
    assert fs.next_period([(2.5, 2.0)]) == pytest.approx(1.8)        # met: 10 % below 2.0
    assert fs.next_period([(2.0, 2.31)]) == pytest.approx(2.31)      # missed: try the result
    assert fs.next_period([(2.0, 2.31), (2.31, 2.35)]) == pytest.approx(2.54)   # 10 % above
    assert fs.next_period([(2.0, 2.3), (3.0, 2.4)]) == pytest.approx(2.5)       # midpoint
    assert fs.next_period([(2.40, 2.45), (2.44, 2.43)]) is None      # 0.04 <= tol
    assert fs.next_period([(2.40, 2.45), (2.44, 2.43)], tol=0.01) == pytest.approx(2.42)
    assert fs.next_period([(2.40, 2.45), (2.41, 2.40)], tol=0.0) is None   # nothing between
    assert fs.next_period([(0.5, 0.2)], t_min=0.5) is None           # already at the floor


def tool_model(floor, noise=0.0):
    """A stand-in for place and route: the achieved period is `floor` when the
    constraint is at or below it, and creeps up when the constraint is loose."""
    def run(t):
        return floor + (0.12 * (t - floor) if t > floor else noise)
    return run


@pytest.mark.parametrize("floor, start", [(2.31, 2.0), (2.31, 2.5), (1.07, 2.5), (4.9, 2.0),
                                          (0.77, 2.5), (3.333, 2.5)])
def test_bisection_converges_on_a_tool_model(floor, start):
    run = tool_model(floor)
    obs = [(start, run(start))]
    for _ in range(40):
        t = fs.next_period(obs, tol=0.05)
        if t is None:
            break
        assert t > 0 and all(abs(t - o[0]) > 1e-9 for o in obs)      # never repeats a run
        obs.append((t, run(t)))
    else:
        pytest.fail("no convergence in 40 rounds")
    t_fail, t_pass = fs.bracket(obs)
    assert t_fail is not None and t_pass is not None
    assert t_pass - t_fail <= 0.05 + 1e-9
    assert t_fail < floor <= t_pass                                  # the bracket holds the answer
    assert len(obs) <= 12
    s = fs.summary(obs)
    assert s["converged"] and s["fmax_met_mhz"] == pytest.approx(1000 / t_pass)
    assert s["fmax_tight_mhz"] >= s["fmax_met_mhz"] - 1e-9


def write_results(path, rows, quartus=False):
    with open(path, "w", newline="") as f:
        if quartus:
            w = csv.writer(f)
            w.writerow(["config", "clock_ns", "fmax_mhz", "restricted_fmax_mhz"])
        else:
            w = csv.writer(f)
            w.writerow(["config", "clock_ns", "wns_ns", "fmax_mhz"])
        w.writerows(rows)


def test_read_results_groups_variants(tmp_path):
    p = tmp_path / "ppa_vivado.csv"
    write_results(p, [("a", 2.5, 0.5, 500.0), ("a__t1800", 1.8, -0.2, 500.0), ("b", 2.0, "", ""),
                      ("c", 2.5, 0.1, 416.7)])
    runs = fs.read_results(p)
    assert sorted(runs) == ["a", "c"]                        # b has no Fmax
    assert runs["a"] == [(1.8, pytest.approx(2.0)), (2.5, pytest.approx(2.0))]
    assert fs.read_results(tmp_path / "missing.csv") == {}

    q = tmp_path / "ppa_quartus.csv"
    write_results(q, [("a", 2.5, 410.0, 400.0), ("b", 2.5, 250.0, "")], quartus=True)
    runs = fs.read_results(q)
    assert runs["a"] == [(2.5, pytest.approx(2.5))]          # restricted Fmax wins
    assert runs["b"] == [(2.5, pytest.approx(4.0))]


@pytest.fixture
def project(tmp_path):
    cfg = tmp_path / "configs.txt"
    cfg.write_text("# NAME TOP CLK_NS PARAMS\na top 2.5 W=8\nb top 2.5 -\nc top 2.5 -\n")
    res = tmp_path / "ppa_vivado.csv"
    write_results(res, [("a", 2.5, 0.5, 500.0), ("b", 2.5, -0.5, 333.3)])
    return cfg, res, tmp_path / "configs_fmax.txt"


def test_sweep_writes_a_config_list(project, capsys):
    cfg, res, out = project
    rc = fs.main(["sweep", "--configs", str(cfg), "--out", str(out), "--periods", "3.0,2.0,2.0"])
    assert rc == 0
    assert fs.read_configs(out) == [
        ("a__t2000", "top", 2.0, "W=8"), ("a__t3000", "top", 3.0, "W=8"),
        ("b__t2000", "top", 2.0, "-"), ("b__t3000", "top", 3.0, "-"),
        ("c__t2000", "top", 2.0, "-"), ("c__t3000", "top", 3.0, "-")]
    assert fs.main(["sweep", "--configs", str(cfg), "--out", str(out), "--periods", "x"]) == 2
    assert fs.main(["sweep", "--configs", str(cfg), "--out", str(out), "--periods", "-1"]) == 2


def test_next_writes_one_round(project, capsys):
    cfg, res, out = project
    assert fs.main(["next", "--configs", str(cfg), "--results", str(res), "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "no result yet" in printed and printed.count("try ") == 2
    assert fs.read_configs(out) == [("a__t1800", "top", 1.8, "W=8"), ("b__t3000", "top", 3.0, "-")]
    # The written list is itself a valid config list for the flows.
    import run_yosys
    assert [c[0] for c in run_yosys.read_configs(out)] == ["a__t1800", "b__t3000"]


def test_next_stops_when_converged(project, capsys):
    cfg, res, out = project
    write_results(res, [("a", 2.5, 0.5, 500.0), ("a__t1960", 1.96, -0.04, 500.0),
                        ("a__t2000", 2.0, 0.0, 500.0)])
    assert fs.main(["next", "--configs", str(cfg), "--results", str(res), "--out", str(out)]) == 0
    assert "converged" in capsys.readouterr().out
    assert fs.read_configs(out) == []


def test_report(project, tmp_path, capsys):
    cfg, res, out = project
    assert fs.main(["report", "--results", str(res), "--csv", str(tmp_path / "r.csv")]) == 0
    printed = capsys.readouterr().out
    assert "a " in printed and "500.0" in printed and "loose" in printed
    with open(tmp_path / "r.csv", newline="") as f:
        rows = {r["config"]: r for r in csv.DictReader(f)}
    assert rows["a"]["pass_ns"] == "2.5" and rows["a"]["fail_ns"] == ""
    assert rows["a"]["fmax_met_mhz"] == "400.0" and rows["a"]["fmax_tight_mhz"] == "500.0"
    assert rows["b"]["fail_ns"] == "2.5" and rows["b"]["pass_ns"] == ""
    assert rows["b"]["tightness"] == "overtight" and rows["b"]["converged"] == "False"
    assert fs.main(["report", "--results", str(tmp_path / "none.csv")]) == 1


def test_bad_config_list_is_reported(tmp_path, capsys):
    cfg = tmp_path / "configs.txt"
    cfg.write_text("a top 2.5\n")
    assert fs.main(["sweep", "--configs", str(cfg), "--out", str(tmp_path / "o"),
                    "--periods", "2"]) == 2
    assert "expected NAME TOP CLK_NS PARAMS" in capsys.readouterr().err
