#!/usr/bin/env python3
"""Draw the README figures into docs/img/.

    python scripts/make_figures.py

    flow.png, flow.svg        the three flows, from the two input lists to the README table
    fmax_search.png           the bisection of scripts/fmax_search.py on a stand-in timing model

docs/img/ppa_yosys.png (and ppa.png once vendor results exist) is drawn by
scripts/ppa_report.py from the CSV files in ppa/results/.
"""
import pathlib
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fmax_search  # noqa: E402

IMG = ROOT / "docs" / "img"
BLUE, ORANGE, GREEN, YELLOW, PURPLE = "#257de0", "#f47230", "#00b894", "#f2a600", "#8e5cd9"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"


def box(ax, x, y, w, h, title, lines=(), color=BLUE, fill=None):
    """A rounded box with a bold title and small text lines; returns its centre."""
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                                linewidth=1.4, edgecolor=color, facecolor=fill or "white"))
    n = len(lines)
    top = y + h / 2 + 0.17 * n
    ax.text(x + w / 2, top, title, ha="center", va="center", fontsize=10, color=INK,
            fontweight="bold", family="DejaVu Sans")
    for k, line in enumerate(lines):
        ax.text(x + w / 2, top - 0.36 * (k + 1), line, ha="center", va="center", fontsize=8.2,
                color=INK2, family="DejaVu Sans Mono" if line.startswith(("ppa", "scripts", "docs"))
                else "DejaVu Sans")
    return x + w / 2, y + h / 2


def arrow(ax, p, q, color=INK2, style="-|>", rad=0.0, ls="-"):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle=style, mutation_scale=12, linewidth=1.2,
                                 color=color, linestyle=ls,
                                 connectionstyle=f"arc3,rad={rad}", shrinkA=0, shrinkB=0))


def flow_diagram():
    fig, ax = plt.subplots(figsize=(12.5, 7.4))
    ax.set_xlim(0, 12.5)
    ax.set_ylim(0, 7.4)
    ax.axis("off")

    # Row 1: inputs
    box(ax, 0.3, 6.0, 3.3, 1.1, "RTL", ["Verilog-2005, no vendor IP"], INK2, "#fafafa")
    box(ax, 4.6, 6.0, 3.3, 1.1, "ppa/files.txt", ["one RTL file per line"], INK2, "#fafafa")
    box(ax, 8.9, 6.0, 3.3, 1.1, "ppa/configs.txt", ["NAME  TOP  CLK_NS  PARAMS"], INK2, "#fafafa")
    ax.plot([1.95, 1.95, 10.55, 10.55], [6.0, 5.6, 5.6, 6.0], color=INK2, linewidth=1.2)
    ax.plot([6.25, 6.25], [6.0, 5.6], color=INK2, linewidth=1.2)

    # Row 2: the three flows
    box(ax, 0.3, 3.75, 3.5, 1.45, "AMD Vivado", ["ppa/vcad/vivado.tcl", "out of context: synthesis,",
                                                  "place and route"], BLUE)
    box(ax, 4.5, 3.75, 3.5, 1.45, "Altera Quartus Prime Pro", ["ppa/vcad/quartus.tcl",
                                                                "synthesis, fit and", "timing analysis"], ORANGE)
    box(ax, 8.7, 3.75, 3.5, 1.45, "Yosys", ["ppa/yosys/run_yosys.py", "synth_xilinx (and synth_intel_alm),",
                                             "cell counts from stat"], GREEN)
    for x in (2.05, 6.25, 10.45):
        arrow(ax, (x, 5.6), (x, 5.22))
    ax.text(4.15, 5.38, "ppa/vcad/run_ppa.sh, on a machine with the vendor tools", ha="center",
            va="center", fontsize=8.2, color=INK2, style="italic")
    ax.text(10.6, 5.38, "anywhere, including CI", ha="left", va="center", fontsize=8.2,
            color=INK2, style="italic")
    ax.plot([0.15, 8.15, 8.15, 0.15, 0.15], [3.6, 3.6, 5.5, 5.5, 3.6], color=GRID, linewidth=1.0,
            linestyle=(0, (4, 3)), zorder=0)

    # Row 3: parsed results
    box(ax, 0.3, 1.85, 7.7, 1.2, "ppa/vcad/parse_reports.py",
        ["ppa/results/ppa_vivado.csv   ppa_quartus.csv   ppa_vivado_hier.csv",
         "LUT, FF, BRAM, DSP, Fmax = 1 / (T − WNS), power"], INK2, "#fafafa")
    box(ax, 8.7, 1.85, 3.5, 1.2, "Yosys estimate", ["ppa/results/ppa_yosys.csv",
                                                     "LUT by size, FF, carry, BRAM, DSP"], INK2, "#fafafa")
    arrow(ax, (2.05, 3.73), (2.05, 3.07))
    arrow(ax, (6.25, 3.73), (6.25, 3.07))
    arrow(ax, (10.45, 3.73), (10.45, 3.07))
    ax.text(2.2, 3.4, "util, timing, power reports", ha="left", va="center", fontsize=8, color=INK2)
    ax.text(6.4, 3.4, "fit summary, timing report", ha="left", va="center", fontsize=8, color=INK2)

    # Row 4: report and Fmax search
    box(ax, 4.5, 0.2, 7.7, 1.05, "scripts/ppa_report.py",
        ["README table between the PPA-TABLE markers, docs/img/ppa.png, --check for CI"], PURPLE)
    box(ax, 0.3, 0.2, 3.5, 1.05, "scripts/fmax_search.py", ["next round of CLK_NS values"], YELLOW)
    arrow(ax, (6.25, 1.83), (6.25, 1.27))
    arrow(ax, (10.45, 1.83), (10.45, 1.27))
    arrow(ax, (2.05, 1.83), (2.05, 1.27))
    # Feedback: new config list back into the vendor flows.
    ax.plot([0.3, 0.02, 0.02, 0.3], [0.72, 0.72, 4.47, 4.47], color=YELLOW, linewidth=1.4)
    arrow(ax, (0.2, 4.47), (0.3, 4.47), color=YELLOW)
    ax.text(0.16, 2.6, "ppa/configs_fmax.txt", rotation=90, ha="center", va="center", fontsize=8,
            color=INK2, family="DejaVu Sans Mono")

    fig.subplots_adjust(left=0.01, right=0.99, top=0.99, bottom=0.01)
    IMG.mkdir(parents=True, exist_ok=True)
    fig.savefig(IMG / "flow.png", dpi=150)
    fig.savefig(IMG / "flow.svg")
    plt.close(fig)


def fmax_search_plot():
    """Run the real bisection of fmax_search.py against a stand-in for place and
    route, and draw the constraint tried in each round."""
    floor = 2.31                      # shortest period the stand-in design reaches

    def stand_in(t):
        # Constraint at or above the limit: timing is met, with less effort as
        # the constraint relaxes. Below the limit: timing is missed, and by more
        # than the limit alone explains, because an over-constrained run gives up.
        return floor + (0.12 * (t - floor) if t >= floor else 0.25 * (floor - t))

    obs = [(2.0, stand_in(2.0))]
    while True:
        t = fmax_search.next_period(obs, tol=0.05)
        if t is None:
            break
        obs.append((t, stand_in(t)))
    t_fail, t_pass = fmax_search.bracket(obs)

    fig, ax = plt.subplots(figsize=(9.5, 4.3))
    rounds = list(range(1, len(obs) + 1))
    ax.axhline(floor, color=INK2, linewidth=1.0, linestyle=(0, (4, 3)))
    ax.text(len(obs) + 0.45, t_pass + 0.01, f"design limit\n{floor:.2f} ns", va="bottom", ha="left",
            fontsize=8.5, color=INK2)
    ax.plot(rounds, [t for t, _p in obs], color=GRID, linewidth=1.6, zorder=1)
    for r, (t, p) in zip(rounds, obs):
        met = p <= t + 1e-9
        ax.scatter([r], [t], s=70, color=GREEN if met else ORANGE, zorder=3,
                   marker="o" if met else "X")
        wns = t - p
        ax.annotate(f"T = {t:.2f}\nWNS {wns:+.2f}", (r, t), textcoords="offset points",
                    xytext=(0, 11 if met else -26), ha="center", fontsize=8, color=INK)
    ax.scatter([], [], s=70, color=GREEN, marker="o", label="timing met")
    ax.scatter([], [], s=70, color=ORANGE, marker="X", label="timing missed")
    ax.axhspan(t_fail, t_pass, color=BLUE, alpha=0.10, zorder=0)
    ax.text(len(obs) + 0.45, t_fail - 0.01, f"final bracket\n{t_fail:.2f} to {t_pass:.2f} ns",
            va="top", ha="left", fontsize=8.5, color=BLUE)
    ax.set_xlim(0.5, len(obs) + 0.4)
    lo = min(t for t, _p in obs)
    hi = max(t for t, _p in obs)
    ax.set_ylim(lo - 0.14, hi + 0.14)
    ax.set_xticks(rounds)
    ax.set_xlabel("round (one place-and-route run each)", fontsize=9.5, color=INK2)
    ax.set_ylabel("clock constraint CLK_NS (ns)", fontsize=9.5, color=INK2)
    ax.set_title("Bisection over the clock constraint, on a stand-in timing model (not a tool result)",
                 loc="left", fontsize=11, color=INK)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=INK2, labelsize=9, length=0)
    ax.legend(frameon=False, fontsize=8.5, loc="lower right", labelcolor=INK2)
    fig.tight_layout()
    fig.subplots_adjust(right=0.86)
    fig.savefig(IMG / "fmax_search.png", dpi=150)
    plt.close(fig)
    return obs


def main():
    flow_diagram()
    obs = fmax_search_plot()
    print(f"wrote docs/img/flow.png, flow.svg, fmax_search.png ({len(obs)} bisection rounds)")


if __name__ == "__main__":
    main()
