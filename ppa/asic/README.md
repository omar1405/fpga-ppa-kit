# SKY130 flow

This flow takes the same Verilog through a standard-cell process: the open SkyWater 130 nm PDK with the `sky130_fd_sc_hd` cells, at the typical corner (25 °C, 1.80 V).

| Step | Tool | Result |
|---|---|---|
| Synthesis | Cadence Genus, [`genus.tcl`](genus.tcl) | `synth.v`, with clock gating |
| Place and route | Cadence Innovus, [`innovus.tcl`](innovus.tcl) | routed netlist, timing, area, design-rule check |
| Simulation | Icarus Verilog | switching activity of the routed netlist, with the routed cell delays |
| Power | Innovus, [`power.tcl`](power.tcl) | power with that activity |

## Run the flow

You need licenses for Genus and Innovus, and Python 3.7 or later, `iverilog` and `vvp` on `PATH`. Put three files of the PDK under one folder. [OpenROAD-flow-scripts](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts) has them in `flow/platforms/sky130hd`.

```text
sky130hd/lef/sky130_fd_sc_hd.tlef
sky130hd/lef/sky130_fd_sc_hd_merged.lef
sky130hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib
```

List your runs in [`ppa/configs_asic.txt`](../configs_asic.txt), in the format of the FPGA list, and start them from the repository root:

```sh
export SKY130_DIR=/path/to/sky130hd
bash ppa/asic/run_asic.sh                    # every configuration
bash ppa/asic/run_asic.sh fifo_w8_d16        # one configuration
```

The logs and reports go to `ppa/runs/<NAME>/asic/`, which Git ignores, and the parsed numbers to `ppa/results/ppa_sky130.csv`. `STATUS_ASIC` in the run folder shows the progress. A finished run is skipped the next time unless you set `FORCE=1`.

The example results use `ASIC_RETIME=1`, which lets Genus move the registers behind a multiplier into it, as an FPGA tool does with a DSP block. The header of [`run_asic.sh`](run_asic.sh) lists all settings.

## Use your own workload

By default [`random_tb.py`](random_tb.py) writes a testbench that gives every input bit a new random value each clock. For a realistic power number, set `ASIC_TB` to a testbench that drives your workload:

- The module is `tb_power` and the netlist is the instance `dut` of `` `TOP``.
- It calls `$sdf_annotate("route.sdf", dut)` and writes `activity.vcd`.
- The clock period is `` `CLK_NS``, and each design parameter is available as `` `PARAM_<name>``.

## Use hard macros

Set `ASIC_MACROS` to a folder with the `.lef`, `.lib` and `.v` files of your macros, such as an SRAM. Innovus places them before the standard cells.

## Know the limits

- Timing covers one corner. A chip also needs the slow and fast corners.
- Wire resistance and capacitance come from the technology LEF, because the open PDK has no extraction file for Innovus.
- The simulation has cell delays but no wire delays.
- The simulation models come from the Liberty file ([`lib2v.py`](lib2v.py)) and have no setup or hold checks. Static timing analysis covers those.
- The design-rule check is the router's own. It is not a sign-off check.
