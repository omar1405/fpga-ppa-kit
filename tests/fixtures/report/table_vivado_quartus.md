| Config | Parameters | LUT | FF | BRAM | DSP | Fmax (MHz) | Dynamic power (mW) | Agilex 3 ALM | Agilex 3 FF | M20K | Agilex 3 DSP | Agilex 3 Fmax (MHz) |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| `alpha` | W=8, D=16 | 1,234 (16 as RAM) | 2,048 | 0.0 | 2 | 500 | 12 | 611 | 2,050 | 0 | 2 | 400 |
| `beta` | W=32 | 310 | 422 | 0.5 | 0 | 444 | 30 | n/a | n/a | n/a | n/a | n/a |
| `gamma` | (defaults) | n/a | n/a | n/a | n/a | n/a | n/a | 77 | 90 | 1 | 0 | 333 |

- **Vivado**: Vivado 2099.1, part `xczu7ev-ffvc1156-2-e` (ZCU104), out-of-context, placed and routed. Fmax is the lowest of three limits: the worst logic path, 1 / (clock period − WNS); the minimum clock period of the cells used, from the pulse-width checks of the timing report (637 MHz for a RAMB36); and the 775 MHz limit of the clock buffer (DS925, speed grade -2), which an out-of-context run does not contain. BRAM counts RAMB36 tiles (a RAMB18 is 0.5).
- **Dynamic power** is Vivado's vectorless estimate at the constrained clock, so compare it between configurations, not against measurements.
- **Agilex 3**: Quartus Pro 99.1.0 Build 1, part `A3CZ999XX00XX0S`, all ports except the clock as virtual pins, restricted Fmax from the timing analyzer.
- n/a means the run is missing or failed. Raw tool reports are not committed; the parsed CSV files are in [`ppa/results/`](ppa/results/).
