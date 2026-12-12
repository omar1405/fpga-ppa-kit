| Config | Parameters | LUT | FF | BRAM | DSP | Fmax (MHz) | Dynamic power (mW) |
|---|---|--:|--:|--:|--:|--:|--:|
| `alpha` | W=8, D=16 | n/a | n/a | n/a | n/a | n/a | n/a |
| `beta` | W=32 | n/a | n/a | n/a | n/a | n/a | n/a |
| `gamma` | (defaults) | n/a | n/a | n/a | n/a | n/a | n/a |

- **Vivado**: Vivado, part `xczu7ev-ffvc1156-2-e` (ZCU104), out-of-context, placed and routed. Fmax = 1 / (clock period − WNS), capped by the clock pulse-width limit. BRAM counts RAMB36 tiles (a RAMB18 is 0.5).
- **Dynamic power** is Vivado's vectorless estimate at the constrained clock, so compare it between configurations, not against measurements.
- n/a means the run is missing or failed. Raw tool reports are not committed; the parsed CSV files are in [`ppa/results/`](ppa/results/).
