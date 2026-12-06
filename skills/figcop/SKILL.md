---
name: figcop
description: "Audit scientific figures (SVG, PNG, and Matplotlib Python scripts) for print-scale font collapse, border bleed, overlapping labels, grayscale and colorblind collisions, rainbow/jet colormaps, truncated bar baselines, legend occlusion, and low DPI before paper submission. Use when checking plots for IEEE, NeurIPS, ICML, ICLR, Nature, or ACM venues, generating 4-panel proof contact sheets, or running /figcop."
---

# Figure Police (`/figcop`)

*Your 10-point label looks great at 10 inches wide. In an 85 mm IEEE column it turns into lint.*

Figure Police inspects publication figures (`.svg`, `.png`, and `.py` Matplotlib scripts) at their real printed column width and flags typography, clipping, colorblindness, grayscale, visual honesty, and DPI failures before reviewers or typesetters do.

## Short Command and Host Syntax

- **Terminal CLI**: `figcop --help` (or `python <skill-dir>/scripts/figcop.py --help`)
- **Antigravity**: `/figcop`
- **Claude**: `/figure-police:figcop`
- **ChatGPT / Codex**: Mention `Figure Police` or `$figcop` with the target figure path

## Four-Stage Inspection Workflow

### 1. Audit Against Real Venue Print Dimensions
Run the zero-dependency auditor against your figure and target venue:

```shell
python <skill-dir>/scripts/figcop.py audit <figure-path> --venue ieee-single --verbose
```

Override column width or minimum DPI anytime (`--width-mm 89`, `--dpi 600`), or export a machine-readable JSON or offline HTML Figure Inspection Lightbox:

```shell
python <skill-dir>/scripts/figcop.py audit <figure-path> --venue neurips --format html --output lightbox.html
python <skill-dir>/scripts/figcop.py audit <figure-path> --format json --fail-under 85
```

Consult `references/venue-dimensions.md` for built-in column widths and `references/color-and-honesty-rules.md` for the 12 deterministic rules (`FIG-01` through `FIG-12`).

### 2. Inspect the 4-Panel Contact Sheet (`preview`)
Generate a side-by-side contact sheet (`Actual Print Width`, `Grayscale Sim`, `Deuteranopia Sim`, `Citation Bounding Boxes`):

```shell
python <skill-dir>/scripts/figcop.py preview <figure-path> --venue ieee-single --preview-dir ./proofs
```

When `Pillow` is installed, `figcop` writes a crisp PNG proof sheet with a millimeter column ruler. Without `Pillow`, it falls back cleanly to a pure-SVG offline proof HTML file.

### 3. Apply Non-Destructive Visual Patches (`style-patch`)
Generate drop-in Matplotlib `rcParams` sized to the target column width and SVG layout diffs without touching plotted numbers:

```shell
python <skill-dir>/scripts/figcop.py style-patch <figure-path> --venue ieee-single
```

Every SVG diff verifies `data_signature` invariance before and after patching so bar heights, line coordinates, and numeric tick values remain untouched.

### 4. Verify Before Camera-Ready Upload
After regenerating or patching the figure, re-run `figcop audit <figure-path> --venue <venue> --fail-under 90` until the Print Readiness Score reaches **Press-Ready (90-100)**. Consult `references/worked-example.md` for a full before-and-after inspection walkthrough.

## Offline Demo

Run the bundled crime-scene ablation fixture anytime with zero setup:

```shell
python <skill-dir>/scripts/figcop.py demo --verbose
```
