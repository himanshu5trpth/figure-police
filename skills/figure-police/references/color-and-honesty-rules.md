# Twelve Deterministic Rules (`FIG-01` .. `FIG-12`)

Every check returns one of five explicit states: `PASS`, `FAIL`, `WARNING`, `NOT_RUN`, or `UNKNOWN`.

| Rule ID | Name | Fail Condition | Warning Condition |
| --- | --- | --- | --- |
| `FIG-01` | Print-Scale Font Size | Any label < 6.0 pt at target `--width-mm` | Any label between 6.0 pt and 7.0 pt |
| `FIG-02` | Border Bleed & Clipping | Text, legend, or data clipped outside SVG `viewBox` or PNG border pixels | — |
| `FIG-03` | Overlapping Text Labels | Pairwise SVG text bounding-box intersection > 12% of smaller box | — |
| `FIG-04` | Axis Labels & Unit Hints | — | Missing `xlabel`/`ylabel`, or Y-axis label lacks units |
| `FIG-05` | WCAG 2.1 Contrast | Text < 4.5:1 or graphical series < 3.0:1 against background | — |
| `FIG-06` | Perceptual Colormap | `jet`, `rainbow`, `hsv`, `gist_rainbow`, or `nipy_spectral` | — |
| `FIG-07` | Grayscale Luminance | Distinct series separated by CIE $\Delta L^* < 10.0$ | Separation $10.0 \le \Delta L^* < 15.0$ |
| `FIG-08` | CVD Collision | Series pair collapses under deuteranopia, protanopia, or tritanopia ($\Delta E < 16.0$) | — |
| `FIG-09` | Bar-Chart Zero Baseline | — | Bar baseline > 0 (suppressed with `--allow-nonzero-bar`) |
| `FIG-10` | Shared-Metric Y-Limits | — | Multiple subplots share a metric with different `ylim` bounds |
| `FIG-11` | Legend Occlusion | SVG legend box intersects plotted bars, lines, or markers | `legend(loc="center")` over a Matplotlib bar chart |
| `FIG-12` | Effective Print DPI | Raster effective DPI < `--dpi` (default 300) | Matplotlib script omits explicit `dpi=` in `savefig()` |

## Recommended Colorblind + Grayscale Palette

Use high-luminance-step pairs that survive both deuteranopia and monochrome office printers:

- Primary Deep Cobalt: `#003F88` ($L^* \approx 27.6$, contrast $10.0:1$ on white)
- Secondary Vermilion: `#D55E00` ($L^* \approx 54.1$, contrast $3.87:1$ on white)
- Tertiary Dark Plum: `#6B21A8` or Dark Teal `#006D5B` with distinct bar hatching (`///`, `...`) or line styles (`--`, `-.`).
