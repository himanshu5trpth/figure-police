# Venue Column Widths and Print Thresholds

Figure Police scales every vector coordinate and Matplotlib `figsize` to the target venue column width before measuring font sizes (`FIG-01`) and raster pixel density (`FIG-12`).

| Venue ID | Publication Slot | Column Width (mm) | Width (in) | Warn Font (pt) | Fail Font (pt) | Min Raster DPI |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `ieee-single` | IEEE Two-Column Single Slot | 85.00 | 3.35 | 7.0 | 6.0 | 300 |
| `ieee-double` | IEEE Two-Column Full Width | 178.00 | 7.01 | 7.0 | 6.0 | 300 |
| `neurips` | NeurIPS Single-Column Textwidth | 139.70 | 5.50 | 7.0 | 6.0 | 300 |
| `icml` | ICML Two-Column Single Slot | 82.55 | 3.25 | 7.0 | 6.0 | 300 |
| `iclr` | ICLR Single-Column Textwidth | 139.70 | 5.50 | 7.0 | 6.0 | 300 |
| `nature-single` | Nature Single Column | 89.00 | 3.50 | 7.0 | 6.0 | 300 |
| `acm-sigconf` | ACM SIGCONF Single Column | 84.70 | 3.33 | 7.0 | 6.0 | 300 |
| `a4-print` | A4 Technical Report / Thesis | 160.00 | 6.30 | 7.0 | 6.0 | 300 |

## Print Scaling Formulas

- **SVG effective font size**:
  $$\text{pt}_{\text{eff}} = \text{font\_size}_{\text{user}} \times \frac{(\text{width\_mm} / 25.4) \times 72}{\text{viewBox\_width}}$$
- **Matplotlib effective font size**:
  $$\text{pt}_{\text{eff}} = \text{fontsize}_{\text{script}} \times \frac{\text{width\_mm} / 25.4}{\text{figsize\_width\_in}}$$
- **Raster effective DPI**:
  $$\text{DPI}_{\text{eff}} = \frac{\text{image\_width\_px}}{\text{width\_mm} / 25.4}$$
