# Worked Example: Rescuing `dense_ablation.svg` for IEEE Single Column

## 1. Run the Initial Audit

```shell
figcop audit examples/crime-scene-plot/dense_ablation.svg --venue ieee-single --verbose
```

Key violations flagged at `85.0 mm`:

1. **`FIG-01` (FAIL)**: 10–12 px SVG labels across a `600 px` `viewBox` shrink to **4.02 pt – 4.82 pt** (< 6.0 pt).
2. **`FIG-02` (FAIL)**: The title at `x=340, y=10` overflows the right and top `viewBox` edges.
3. **`FIG-03` (FAIL)**: `ResNet-50-Baseline` and `ResNet-50-Ablation` tick bounding boxes overlap.
4. **`FIG-04` (WARNING)**: Y-axis label `"Performance"` has no unit hint (`(%)`).
5. **`FIG-05` (FAIL)**: Annotation `#cbd5e1` against `#ffffff` scores `1.48:1` (< 4.5:1).
6. **`FIG-07` & `FIG-08` (FAIL)**: `#e53935` (red) vs `#43a047` (green) collapse to $\Delta L^* = 3.2$ in grayscale and $\Delta E < 12$ under deuteranopia.
7. **`FIG-09` (WARNING)**: Bar baseline starts at `80` instead of `0`.
8. **`FIG-11` (FAIL)**: Legend box `(260, 110, 175, 62)` overlaps bars.

## 2. Generate a Non-Destructive Style Patch

```shell
figcop style-patch examples/crime-scene-plot/dense_ablation.svg --venue ieee-single
```

Copy the emitted `rcParams` block (with `figsize=(3.35, 2.28)`, `font.size=8.0`, `savefig.dpi=300`, `viridis`, and `#003F88` / `#D55E00`), move the legend into top whitespace, start the bar chart at `0`, and add `(%)` to the Y-axis title.

## 3. Re-Verify Clean Control (`clean_publication.svg`)

```shell
figcop audit examples/crime-scene-plot/clean_publication.svg --venue ieee-single --fail-under 90
```

Outcome: **100/100 (Press-Ready)** with exit code `0`.
