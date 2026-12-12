| Config | Parameters | LUT | FF | BRAM | DSP | Fmax (MHz) | Dynamic power (mW) |
|---|---|--:|--:|--:|--:|--:|--:|
| `alpha` | W=8, D=16 | 1,234 (16 as RAM) | 2,048 | 0.0 | 2 | 500 | 12 |
| `beta` | W=32 | 310 | 422 | 0.5 | 0 | 444 | 30 |
| `gamma` | (defaults) | n/a | n/a | n/a | n/a | n/a | n/a |

- **Vivado**: Vivado 2099.1, part `xczu7ev-ffvc1156-2-e` (ZCU104), out-of-context, placed and routed. Fmax = 1 / (clock period − WNS), capped by the clock pulse-width limit. BRAM counts RAMB36 tiles (a RAMB18 is 0.5).
- **Dynamic power** is Vivado's vectorless estimate at the constrained clock, so compare it between configurations, not against measurements.
- n/a means the run is missing or failed. Raw tool reports are not committed; the parsed CSV files are in [`ppa/results/`](ppa/results/).
