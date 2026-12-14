# fpga-ppa-kit

Measure the performance, power and area of a Verilog design on FPGAs and on the open SKY130 process, from a source list and a parameter matrix. The kit includes a ready/valid pipelined multiplier, synchronous FIFO, and adder tree, with self-checking simulations and example sweeps.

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

## Run the SKY130 flow

The same source list also goes through synthesis, place and route, and simulation-based power on the open SkyWater 130 nm process with Cadence Genus and Innovus. See the [SKY130 flow guide](ppa/asic/README.md).

```sh
export SKY130_DIR=/path/to/sky130hd
bash ppa/asic/run_asic.sh
```

## Example results

Nine configurations have resource counts from Yosys 0.70+370 for both [UltraScale+](ppa/results/ppa_yosys.csv) and [Cyclone V](ppa/results/ppa_yosys_alm.csv). For example, the 32-bit, 512-entry FIFO maps to 35 LUTs, 64 FFs, and 0.5 RAMB36 tiles on the UltraScale+ flow. The Cyclone V flow reports 30 logic ALUTs, 39 arithmetic ALUTs, 64 FFs, and two M10K blocks for the same configuration.

![Resource counts for the UltraScale+ example sweep](docs/img/ppa_yosys.png)

These counts come from synthesis. The next table holds the Vivado place-and-route results for the same nine configurations. The goal for every example is 250 MHz or more, and all of them are far above it. Vivado gets a tighter clock, so that the reported Fmax is the limit of the design and not of the constraint.

<!-- PPA-TABLE:BEGIN -->
| Config | Parameters | LUT | FF | BRAM | DSP | Fmax (MHz) | Dynamic power (mW) |
|---|---|--:|--:|--:|--:|--:|--:|
| `mul_s27x18_p1` | AW=27, BW=18, SIGNED=1, STAGES=1 | 28 | 94 | 0.0 | 1 | 465 | 5 |
| `mul_s27x18_p3` | AW=27, BW=18, SIGNED=1, STAGES=3 | 28 | 96 | 0.0 | 1 | 775 | 5 |
| `mul_u32x32_p4` | AW=32, BW=32, SIGNED=0, STAGES=4 | 37 | 186 | 0.0 | 4 | 638 | 12 |
| `fifo_w8_d16` | DW=8, DEPTH=16 | 24 (8 as RAM) | 37 | 0.0 | 0 | 775 | 2 |
| `fifo_w32_d512` | DW=32, DEPTH=512 | 36 | 32 | 0.5 | 0 | 637 | 7 |
| `fifo_w64_d2048` | DW=64, DEPTH=2048 | 38 | 38 | 0.0 (+1 URAM) | 0 | 600 | 16 |
| `add_n4_w16` | N=4, W=16, SIGNED=0 | 63 | 93 | 0.0 | 0 | 775 | 3 |
| `add_n16_w16` | N=16, W=16, SIGNED=0 | 265 | 313 | 0.0 | 0 | 775 | 13 |
| `add_n64_w32` | N=64, W=32, SIGNED=0 | 2,096 | 2,234 | 0.0 | 0 | 647 | 106 |

- **Vivado**: Vivado 2025.2, part `xczu7ev-ffvc1156-2-e` (ZCU104), out-of-context, placed and routed. Fmax is the lowest of three limits: the worst logic path, 1 / (clock period − WNS); the minimum clock period of the cells used, from the pulse-width checks of the timing report (637 MHz for a RAMB36); and the 775 MHz limit of the clock buffer (DS925, speed grade -2), which an out-of-context run does not contain. BRAM counts RAMB36 tiles (a RAMB18 is 0.5).
- **Dynamic power** is Vivado's vectorless estimate at the constrained clock, so compare it between configurations, not against measurements.
- n/a means the run is missing or failed. Raw tool reports are not committed; the parsed CSV files are in [`ppa/results/`](ppa/results/).
<!-- PPA-TABLE:END -->

![LUTs, flip-flops and Fmax per configuration](docs/img/ppa.png)

### SKY130 at 250 MHz

The same RTL placed and routed on SkyWater 130 nm with a 4 ns clock. Power uses the simulated activity of the routed netlist with random inputs.

<!-- ASIC-TABLE:BEGIN -->
| Config | Parameters | Clock (MHz) | Setup slack (ns) | Cells | Cell area (µm²) | Core area (µm²) | Power (mW) | Clock tree share |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| `mul_s16x16_p3` | AW=16, BW=16, SIGNED=1, STAGES=3 | 250 | 0.13 | 870 | 11,188 | 16,995 | 5.17 | 12% |
| `mul_s27x18_p4` | AW=27, BW=18, SIGNED=1, STAGES=4 | 250 | 0.14 | 1,723 | 21,852 | 32,949 | 10.42 | 11% |
| `mul_u32x32_p4` | AW=32, BW=32, SIGNED=0, STAGES=4 | 250 | 0.06 | 3,217 | 43,354 | 65,395 | 20.97 | 11% |
| `fifo_w8_d16` | DW=8, DEPTH=16 | 250 | 1.36 | 403 | 5,370 | 8,008 | 0.93 | 30% |
| `fifo_w32_d64` | DW=32, DEPTH=64 | 250 | 0.26 | 3,831 | 57,341 | 86,618 | 4.47 | 29% |
| `add_n4_w16` | N=4, W=16, SIGNED=0 | 250 | 0.51 | 268 | 3,891 | 5,886 | 1.80 | 18% |
| `add_n16_w16` | N=16, W=16, SIGNED=0 | 250 | 0.75 | 1,172 | 15,933 | 24,320 | 7.46 | 15% |
| `add_n64_w32` | N=64, W=32, SIGNED=0 | 250 | 0.04 | 12,217 | 136,237 | 205,830 | 63.43 | 13% |
<!-- ASIC-TABLE:END -->

Every run ends without design-rule violations in the router's check and without open signal nets. The numbers cover the typical corner only. See [the limits](ppa/asic/README.md#know-the-limits).
