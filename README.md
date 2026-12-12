# fpga-ppa-kit

Sweep FPGA resource usage from a Verilog source list and a parameter matrix. The kit includes a ready/valid pipelined multiplier, synchronous FIFO, and adder tree, with self-checking simulations and example sweeps.

## Run locally

Use Python 3.12, GNU Make, Icarus Verilog, Verilator, and Yosys. Install pytest for the tests and matplotlib for the plots. On Windows, use GNU Make with the tools and a POSIX Bash on `PATH`. Pass `PY=python` if Python is installed under that name.

```sh
python -m pip install pytest matplotlib
make test
make yosys
```

`make test` checks the configuration files, lints the RTL, runs the Python and Verilog tests, and synthesizes the example matrix. `make yosys` writes the AMD UltraScale+ and Intel Cyclone V synthesis CSVs under `build/yosys/`. Pass `--only`, `--out`, and `--runs` to run a single configuration and choose the output paths.

```sh
python ppa/yosys/run_yosys.py --only fifo_w32_d512 --alm \
  --out build/fifo/ppa_yosys.csv --runs build/fifo/runs
```

## Add a design

Put one repository-relative RTL file path per line in [`ppa/files.txt`](ppa/files.txt). Give each run a unique name in [`ppa/configs.txt`](ppa/configs.txt). The four fields are `NAME TOP CLK_NS PARAMS`. Use a comma-separated list for parameters, or `-` for the defaults. The vendor flows constrain the `clk` input of the top module to `CLK_NS`.

```text
# NAME         TOP       CLK_NS  PARAMS
fifo_w32_d512  sync_fifo 2.5     DW=32,DEPTH=512
```

Run `python scripts/check_configs.py` to check the top, its clock port, and parameter names. The Yosys runner also accepts `--root`, `--files`, and `--configs` for another project's sources and sweep matrix.

## Run vendor implementation

On a Linux host with licensed tools, put `vivado` and `quartus_sh` on `PATH` or configure the CMC launchers described in the [vendor flow guide](ppa/README.md).

```sh
bash ppa/vcad/run_ppa.sh vivado
bash ppa/vcad/run_ppa.sh quartus
python scripts/ppa_report.py
```

The launcher records reports under `ppa/runs/` and parses CSVs into `ppa/results/`. It skips completed runs by default. Use `scripts/fmax_search.py` to summarize achieved clocks or propose another round of clock constraints.

## Example results

Nine configurations have resource counts from Yosys 0.70+370 for both [UltraScale+](ppa/results/ppa_yosys.csv) and [Cyclone V](ppa/results/ppa_yosys_alm.csv). For example, the 32-bit, 512-entry FIFO maps to 35 LUTs, 64 FFs, and 0.5 RAMB36 tiles on the UltraScale+ flow. The Cyclone V flow reports 30 logic ALUTs, 39 arithmetic ALUTs, 64 FFs, and two M10K blocks for the same configuration.

![Resource counts for the UltraScale+ example sweep](docs/img/ppa_yosys.png)

These counts come from synthesis. Device utilization, timing, and power require implementation data. Vendor automation is covered by shell tests with simulated vendor commands. The repository has no vendor run results yet.

<!-- PPA-TABLE:BEGIN -->
| Config | Parameters | LUT | FF | BRAM | DSP | Fmax (MHz) | Dynamic power (mW) |
|---|---|--:|--:|--:|--:|--:|--:|
| `mul_s27x18_p1` | AW=27, BW=18, SIGNED=1, STAGES=1 | n/a | n/a | n/a | n/a | n/a | n/a |
| `mul_s27x18_p3` | AW=27, BW=18, SIGNED=1, STAGES=3 | n/a | n/a | n/a | n/a | n/a | n/a |
| `mul_u32x32_p4` | AW=32, BW=32, SIGNED=0, STAGES=4 | n/a | n/a | n/a | n/a | n/a | n/a |
| `fifo_w8_d16` | DW=8, DEPTH=16 | n/a | n/a | n/a | n/a | n/a | n/a |
| `fifo_w32_d512` | DW=32, DEPTH=512 | n/a | n/a | n/a | n/a | n/a | n/a |
| `fifo_w64_d2048` | DW=64, DEPTH=2048 | n/a | n/a | n/a | n/a | n/a | n/a |
| `add_n4_w16` | N=4, W=16, SIGNED=0 | n/a | n/a | n/a | n/a | n/a | n/a |
| `add_n16_w16` | N=16, W=16, SIGNED=0 | n/a | n/a | n/a | n/a | n/a | n/a |
| `add_n64_w32` | N=64, W=32, SIGNED=0 | n/a | n/a | n/a | n/a | n/a | n/a |

- **Vivado**: Vivado, part `xczu7ev-ffvc1156-2-e` (ZCU104), out-of-context, placed and routed. Fmax is the lowest of three limits: the worst logic path, 1 / (clock period − WNS); the minimum clock period of the cells used, from the pulse-width checks of the timing report (637 MHz for a RAMB36); and the 775 MHz limit of the clock buffer (DS925, speed grade -2), which an out-of-context run does not contain. BRAM counts RAMB36 tiles (a RAMB18 is 0.5).
- **Dynamic power** is Vivado's vectorless estimate at the constrained clock, so compare it between configurations, not against measurements.
- n/a means the run is missing or failed. Raw tool reports are not committed; the parsed CSV files are in [`ppa/results/`](ppa/results/).

**Yosys estimate (pre-route).** No vendor result exists yet for the configurations below. These are synthesis-only cell counts, with no placement, routing, timing or power, so they are estimates and not final PPA.

| Config | Parameters | LUT (est.) | LUT1 / 2 / 3 / 4 / 5 / 6 | FF (est.) | Carry (est.) | BRAM (est.) | DSP (est.) |
|---|---|--:|--:|--:|--:|--:|--:|
| `mul_s27x18_p1` | AW=27, BW=18, SIGNED=1, STAGES=1 | 50 | 0 / 2 / 1 / 1 / 1 / 45 | 139 | 0 | 0.0 | 1 |
| `mul_s27x18_p3` | AW=27, BW=18, SIGNED=1, STAGES=3 | 50 | 0 / 2 / 1 / 1 / 1 / 45 | 231 | 0 | 0.0 | 1 |
| `mul_u32x32_p4` | AW=32, BW=32, SIGNED=0, STAGES=4 | 244 (64 as RAM) | 0 / 115 / 0 / 1 / 0 / 64 | 199 | 15 | 0.0 | 4 |
| `fifo_w8_d16` | DW=8, DEPTH=16 | 28 (8 as RAM) | 7 / 4 / 1 / 2 / 3 / 3 | 33 | 3 | 0.0 | 0 |
| `fifo_w32_d512` | DW=32, DEPTH=512 | 35 | 12 / 8 / 0 / 1 / 4 / 10 | 64 | 6 | 0.5 | 0 |
| `fifo_w64_d2048` | DW=64, DEPTH=2048 | 42 | 14 / 8 / 0 / 5 / 2 / 13 | 102 | 6 | 4.0 | 0 |
| `add_n4_w16` | N=4, W=16, SIGNED=0 | 72 | 0 / 53 / 0 / 1 / 0 / 18 | 93 | 8 | 0.0 | 0 |
| `add_n16_w16` | N=16, W=16, SIGNED=0 | 276 | 0 / 255 / 0 / 1 / 0 / 20 | 313 | 38 | 0.0 | 0 |
| `add_n64_w32` | N=64, W=32, SIGNED=0 | 2,116 | 0 / 2,077 / 0 / 1 / 0 / 38 | 2,221 | 285 | 0.0 | 0 |

- **Yosys**: Yosys 0.70+370, `synth_xilinx -family xcup`, flattened, no I/O buffers. Carry is in CARRY8 units (Yosys maps CARRY4 cells; two make one unit). BRAM counts RAMB36 tiles (a RAMB18 is 0.5).
- Expect differences from the vendor numbers: Vivado packs two small LUTs into one LUT6, and absorbs pipeline registers into DSP and block RAM primitives, which Yosys does not do for this family.
<!-- PPA-TABLE:END -->
