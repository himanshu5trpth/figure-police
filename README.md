<div align="center">

<img src="assets/logo.png" alt="Figure Police logo" width="220" />

# Figure Police

*Your 10-point label looks sharp at 10 inches wide. In an 85 mm column it turns into lint.*

[![MIT license](https://img.shields.io/badge/license-MIT-287c65)](LICENSE) [![Version 0.1.0](https://img.shields.io/badge/version-0.1.0-4268b2)](#status) [![Platforms](https://img.shields.io/badge/platforms-ChatGPT%20%7C%20Codex%20%7C%20Claude%20%7C%20Antigravity-6957a0)](#platform-packages) [![CI workflow](https://img.shields.io/badge/CI-unittest-3b82f6)](.github/workflows/ci.yml)

</div>

Figure Police (`figcop` / `/figcop`) audits SVG figures, PNG charts, and Python Matplotlib scripts at their actual printed column width. It catches sub-6pt labels, border clipping, overlapping text, red-green colorblind and grayscale collisions, `jet` colormaps, truncated bar baselines, legend occlusion, and low-DPI rasters before submission, then builds a 4-panel contact sheet, a Print Readiness Score from 0 to 100, and non-destructive style patches.

## Why it matters and who benefits

Plots that look crisp inside a browser tab or full-screen Jupyter notebook break in print. Shrinking a 10-inch figure into an 85 mm IEEE column cuts font size by two thirds, grayscale office printers flatten red and green bars into one shade of mud, and `dpi=72` PNG exports blur under peer review zoom.

- **Researchers and paper authors** audit figures against real column widths for `ieee-single`, `ieee-double`, `neurips`, `icml`, `iclr`, `nature-single`, `acm-sigconf`, and `a4-print` before camera-ready deadlines.
- **Students and lab teams** generate side-by-side grayscale and deuteranopia contact sheets plus copyable Matplotlib `rcParams` patches sized to the target column.
- **Developers and scientific maintainers** gate figure pipelines in CI with `--fail-under`, JSON output, and a single-file offline HTML Figure Inspection Lightbox.

## How it works

![Figure Police quick overview](assets/overview.png)

## See it run

![Figure Police terminal and Lightbox walkthrough](assets/demo.gif)

[Read the full recorded command transcript](assets/demo-transcript.txt)

## Platform packages

| Platform | Skill location | Invocation |
| --- | --- | --- |
| Claude | `skills/figcop/SKILL.md` with `.claude-plugin/plugin.json` | `/figure-police:figcop` where plugin skills are supported |
| Antigravity | `skills/figcop/SKILL.md` with `plugin.json` | `/figcop` where skill slash commands are supported |
| ChatGPT / Codex | `skills/figure-police/SKILL.md` with `plugin.json` | Mention `Figure Police` or `$figcop` with the target path |
| GitHub / CLI | `figure-police/SKILL.md` with runtime, launchers, and tests | Run `figcop --help` locally or load the skill in a compatible host |

The core runtime requires Python 3.10 or newer and zero third-party packages. Installing optional `Pillow` enables PNG 4-panel contact sheets, and optional `matplotlib` enables `--execute` rendering for `.py` scripts.

## Install from GitHub or direct download

One repository works for **Claude**, **Antigravity**, **ChatGPT / Codex**, and local CLI use.

```shell
# Claude (run inside Claude)
/plugin marketplace add himanshu5trpth/figure-police
/plugin install figure-police@figure-police-marketplace

# Antigravity (Windows PowerShell)
git clone https://github.com/himanshu5trpth/figure-police.git "$HOME\.gemini\config\plugins\figure-police"

# Antigravity (macOS / Linux)
git clone https://github.com/himanshu5trpth/figure-police.git ~/.gemini/config/plugins/figure-police

# ChatGPT / Codex (Windows PowerShell)
git clone https://github.com/himanshu5trpth/figure-police.git "$HOME\.codex\skills\figure-police"

# Local CLI install via pip (zero-dependency core, or add [images] for Pillow proofs)
git clone https://github.com/himanshu5trpth/figure-police.git
cd figure-police
python -m pip install .
python -m pip install ".[images]"
figcop --help

# Direct ZIP download
curl -L -o figure-police.zip https://github.com/himanshu5trpth/figure-police/archive/refs/heads/main.zip
```

After extracting the ZIP archive, run `python figure-police/scripts/figcop.py --help` or add the folder to `PATH` to call `figcop.cmd` on Windows and `sh ./figcop` on macOS or Linux. You can also copy the portable skill into any project workspace with `figcop install-host antigravity --workspace /path/to/project` (or `claude`, `codex`, `cursor`).

## Quick start

Run the bundled offline demo against `examples/crime-scene-plot/dense_ablation.svg` first:

```shell
figcop --help
figcop --version
figcop demo --verbose
figcop venues
figcop audit examples/crime-scene-plot/dense_ablation.svg --venue ieee-single --format html --output lightbox.html
figcop audit examples/crime-scene-plot/clean_publication.svg --venue ieee-single --fail-under 90
figcop preview examples/crime-scene-plot/dense_ablation.svg --venue ieee-single --preview-dir ./proofs
figcop style-patch examples/crime-scene-plot/make_plot.py --venue neurips
figcop doctor
```

## Detailed workflow

![Figure Police full component architecture](assets/architecture.png)

1. **Load and normalize (`figure_loader.py`)**: Dispatches `.svg`, `.png`, and `.py` inputs into one intermediate representation (`FigureIR`). SVG parsing reads `viewBox`, text anchors, transforms, bars, polylines, fills, and subplot bounds via `xml.etree.ElementTree`. PNG parsing decodes `IHDR`, `pHYs`, and `IDAT` pixels using pure Python stdlib (upgraded automatically when Pillow is installed) to detect border bleed and dominant series colors. Python `.py` inspection walks Matplotlib AST calls safely without running arbitrary code unless `--execute` is passed.
2. **Audit against venue constraints (`venue_specs.py` + `rules_engine.py`)**: Scales fonts and raster dimensions to the selected venue width (`--venue` or `--width-mm`) and evaluates 12 deterministic rules (`FIG-01` through `FIG-12`). Every rule returns `PASS`, `FAIL`, `WARNING`, `NOT_RUN`, or `UNKNOWN` and feeds the 0 to 100 Print Readiness Score.
3. **Render the 4-panel proof (`contact_sheet.py`)**: Builds a side-by-side contact sheet showing Actual Print Width with a millimeter ruler, ITU-R BT.709 Grayscale simulation, Machado Deuteranopia simulation, and Citation Bounding Boxes. When Pillow is absent, it emits a self-contained pure-SVG proof HTML file.
4. **Emit non-destructive patches and Lightbox reports (`visual_fixer.py` + `reporters.py`)**: Produces copyable Matplotlib `rcParams` blocks and unified SVG layout diffs while checking `data_signature` invariance so plotted numbers stay untouched. Reports render as terminal text, JSON, Markdown, or the offline dark-mode HTML Figure Inspection Lightbox.

## Twelve rules and Print Readiness Score

| Rule | Check | What triggers a failure or warning |
| --- | --- | --- |
| `FIG-01` | Print-Scale Font Size | Label shrinks below `6.0pt` (`FAIL`) or `7.0pt` (`WARNING`) at target `--width-mm` |
| `FIG-02` | Border Bleed & Clipping | Text, legend, or geometry clips outside SVG `viewBox` or PNG canvas edges |
| `FIG-03` | Overlapping Text Labels | Pairwise SVG text bounding boxes intersect by more than 12% |
| `FIG-04` | Axis Labels & Unit Hints | Missing `xlabel`/`ylabel` or Y-axis label lacks units (`WARNING`) |
| `FIG-05` | WCAG 2.1 Contrast | Text contrast `< 4.5:1` or graphical series `< 3.0:1` against background |
| `FIG-06` | Perceptual Colormap | Non-perceptual `jet`, `rainbow`, `hsv`, `gist_rainbow`, or `nipy_spectral` |
| `FIG-07` | Grayscale Luminance | Distinct series separated by CIE $\Delta L^* < 10.0$ (`FAIL`) or `< 15.0` (`WARNING`) |
| `FIG-08` | CVD Collision | Series pair collapses under deuteranopia, protanopia, or tritanopia ($\Delta E < 16.0$) |
| `FIG-09` | Bar-Chart Zero Baseline | Bar Y-axis starts above `0` (`WARNING`, bypassed with `--allow-nonzero-bar`) |
| `FIG-10` | Shared-Metric Y-Limits | Multiple subplots share a metric with mismatched `ylim` bounds (`WARNING`) |
| `FIG-11` | Legend Occlusion | Legend box overlaps plotted bars, lines, or markers |
| `FIG-12` | Effective Print DPI | Raster effective DPI falls below `--dpi` (default `300`) at target width |

Scores from 90 to 100 earn **Press-Ready**. Scores from 75 to 89 earn **Minor Galley Edits**. Scores from 50 to 74 earn **Desk-Reject Hazard**. Scores below 50 earn **Crime Scene on Paper**.

## Commands and options

| Command | Purpose |
| --- | --- |
| `figcop audit TARGET` | Audit an `.svg`, `.png`, `.py` Matplotlib script, or a directory of figures against venue rules |
| `figcop preview TARGET` | Generate a 4-panel print and colorblind contact sheet proof |
| `figcop venues` | List built-in publication venue widths, font limits, and DPI rules |
| `figcop style-patch [TARGET]` | Emit non-destructive Matplotlib `rcParams` and SVG layout diffs |
| `figcop demo` | Run an offline audit of `examples/crime-scene-plot/dense_ablation.svg` |
| `figcop install-host HOST --workspace DIR` | Copy the portable `/figcop` skill into `claude`, `antigravity`, `codex`, or `cursor` |
| `figcop doctor` | Verify Python runtime, optional Pillow/Matplotlib adapters, and fixtures |

Supported options: `--venue`, `--width-mm`, `--dpi`, `--allow-nonzero-bar`, `--preview-dir`, `--fail-under`, `--execute`, `--config`, `--output`, `--format {terminal,json,markdown,html}`, `--verbose`, `--quiet`, `--dry-run`, `--help`, `--version`.

Pass a directory to audit its figures in filename order: `figcop audit figures/ --format markdown --fail-under 85`.
The terminal, Markdown, and JSON summaries show each score and its highest-penalty failing rule.
The command exits 1 if any figure falls below the threshold. Directory audits skip subdirectories
and symlinks, inspect Python scripts without executing them, and do not generate previews.

## Testing

Run the standard-library test suite from the repository root:

```shell
python -m unittest discover -s tests -v
```

## Status

Version 0.1.0 is verified with `unittest` on Python 3.11 in the `smk` Conda environment, covering both the zero-dependency standard-library core and optional Pillow contact sheets. A GitHub Actions CI matrix for Python 3.10, 3.11, and 3.12 lives in `.github/workflows/ci.yml`.

## License

MIT. Copyright (c) 2026 Himanshu Tripathi.
