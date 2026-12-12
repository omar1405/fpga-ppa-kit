# Test fixtures

Small, hand-written excerpts in the report formats of the tools. They hold only
the table rows the parsers read, and every number in them is invented: none of
these files is the output of a real tool run.

| Folder | Format |
|---|---|
| `runs/<config>/vivado/` | `summary.txt`, `util.rpt`, `util_hier.rpt`, `timing.rpt`, `power.rpt` as written by `ppa/vcad/vivado.tcl` |
| `runs/<config>/quartus/` | `summary.txt`, `*.fit.summary`, `*.sta.rpt` as written by `ppa/vcad/quartus.tcl` |
| `yosys/` | text of the Yosys `stat` command in the old (0.33) and new (0.5x and later) layouts |
| `report/` | parsed CSV files, a config list and the README tables expected from them |
