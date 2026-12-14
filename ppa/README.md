# FPGA sweep flows

All flows use the same [`files.txt`](files.txt) and [`configs.txt`](configs.txt). Run these commands from the repository root. The top-level [`README`](../README.md) describes the file formats.

| Flow | Default target | Stage |
|---|---|---|
| [Yosys](yosys/run_yosys.py) | `xcup`, with optional `cyclonev` | Mapped resource counts |
| [Vivado](vcad/vivado.tcl) | `xczu7ev-ffvc1156-2-e` (ZCU104) | Out-of-context synthesis, placement, routing, timing, and vectorless power |
| [Quartus Prime Pro](vcad/quartus.tcl) | Installed Agilex 3 device | Synthesis, fit, and timing with virtual pins |

For standard cells, see the [SKY130 flow](asic/README.md).

## Vendor tools

Run the launcher on Linux. It uses CMC launchers when present and otherwise resolves the tool binaries on `PATH`. Set `VIVADO_CSH` or `QUARTUS_CSH` to use alternate CMC launchers. Use `VIVADO_PART` and `QUARTUS_PART` to select devices.

```sh
bash ppa/vcad/run_ppa.sh          # both tools
bash ppa/vcad/run_ppa.sh vivado   # Vivado only
```

Use `PPA_FILES_LIST`, `PPA_CONFIGS`, `PPA_RUNS`, and `PPA_RESULTS` for alternate inputs or outputs. Check `ppa/runs/STATUS` and each run's `EXIT` file after a sweep. A `DONE` marker skips that run on the next invocation. `FORCE=1` rebuilds its run directory. Raw logs and reports stay under `ppa/runs/`, which Git ignores.

```sh
python scripts/ppa_report.py          # refresh README and plots from the CSVs
python scripts/ppa_report.py --check  # verify the README table matches the CSVs
```

The Vivado estimate is the lowest of three limits: the requested period minus the worst setup slack, the minimum clock period of the cells from the report's pulse-width checks, and the data-sheet limit of the global clock buffer, which an out-of-context run does not contain. Quartus reports its own restricted Fmax. These are block-level timing estimates. Vivado's dynamic power uses vectorless activity estimates at the constrained clock. Yosys runs provide resource counts and ignore the clock constraint. Compare outputs from the same tool, family, and measurement stage.
