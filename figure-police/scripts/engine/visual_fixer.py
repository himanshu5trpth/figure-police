"""Non-destructive visual repair suggestions & Matplotlib/SVG diff generator.

Guarantees plotted data integrity: verifies via `FigureIR.data_signature` that
any patched SVG preserves the exact numeric data values and series coordinates.
"""

from __future__ import annotations

import difflib
import re
import tempfile
from pathlib import Path
from typing import Any

from .figure_loader import load_svg
from .models import FigureIR, RuleResult
from .venue_specs import VenueSpec

OKABE_ITO_HEX = ["#003F88", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9"]


def build_matplotlib_style_patch(ir: FigureIR, venue: VenueSpec) -> str:
    """Return a drop-in Matplotlib rcParams block sized for the target venue."""
    width_in = venue.width_mm / 25.4
    height_in = round(width_in * 0.68, 2)
    lines = [
        "# Figure Police (`figcop`) non-destructive Matplotlib style patch",
        f"# Target venue: {venue.venue_id} ({venue.width_mm:.1f} mm = {width_in:.2f} in)",
        "import matplotlib as mpl",
        "from cycler import cycler",
        "",
        "mpl.rcParams.update({",
        f'    "figure.figsize": ({width_in:.2f}, {height_in:.2f}),',
        f'    "figure.dpi": {venue.min_dpi},',
        f'    "savefig.dpi": {venue.min_dpi},',
        '    "savefig.bbox": "tight",',
        '    "savefig.pad_inches": 0.04,',
        f'    "font.size": {max(8.0, venue.min_font_pt + 1.0):.1f},',
        f'    "axes.labelsize": {max(8.0, venue.min_font_pt + 1.0):.1f},',
        f'    "xtick.labelsize": {venue.min_font_pt:.1f},',
        f'    "ytick.labelsize": {venue.min_font_pt:.1f},',
        f'    "legend.fontsize": {venue.min_font_pt:.1f},',
        '    "image.cmap": "viridis",',
        '    "axes.prop_cycle": cycler(color=["#003F88", "#D55E00", "#009E73", "#CC79A7", "#E69F00"]),',
        "})",
    ]
    if ir.has_bar_chart and ir.bar_baseline_nonzero:
        lines.append("# Remember: remove truncated `plt.ylim(bottom > 0)` on bar charts or pass `--allow-nonzero-bar`.")
    return "\n".join(lines) + "\n"


def build_svg_diff_patch(ir: FigureIR, venue: VenueSpec) -> tuple[str, bool, str]:
    """Synthesize a non-mutating SVG visual patch diff and verify data invariance.

    Returns `(unified_diff, data_preserved, patched_svg_text)`.
    """
    if ir.kind != "svg" or not ir.raw_svg_text:
        return ("", True, "")

    orig = ir.raw_svg_text
    patched = orig

    # 1. Scale up tiny font sizes so smallest label reaches >= venue.min_font_pt
    if ir.viewbox and ir.texts:
        vb_w = ir.viewbox[2]
        scale_pt_per_unit = (venue.width_mm / 25.4 * 72.0) / vb_w
        min_raw_needed = (venue.min_font_pt + 0.5) / max(1e-6, scale_pt_per_unit)

        def _bump_font(m: re.Match[str]) -> str:
            val = float(m.group(1))
            if val * scale_pt_per_unit < venue.min_font_pt:
                return f'font-size="{min_raw_needed:.1f}"'
            return m.group(0)

        patched = re.sub(r'font-size="([0-9]+(?:\.[0-9]+)?)"', _bump_font, patched)

    # 2. Replace classic red/green collision hex/names with Okabe-Ito colorblind-safe colors
    replacements = [
        ("#e53935", "#0072B2"),
        ("#d62728", "#0072B2"),
        ("#ff0000", "#0072B2"),
        ("#43a047", "#D55E00"),
        ("#2ca02c", "#D55E00"),
        ("#008000", "#D55E00"),
        ('fill="red"', 'fill="#0072B2"'),
        ('fill="green"', 'fill="#D55E00"'),
    ]
    for old_c, new_c in replacements:
        patched = re.sub(re.escape(old_c), new_c, patched, flags=re.IGNORECASE)

    # 3. Expand viewBox slightly if border bleed was detected
    if ir.viewbox:
        vx, vy, vw, vh = ir.viewbox
        has_clip = any(t.bbox.outside_bounds(vx, vy, vw, vh, tol=0.5) for t in ir.texts)
        if has_clip:
            pad = 28.0
            new_vb = f'viewBox="{vx - pad:g} {vy - pad:g} {vw + pad * 2:g} {vh + pad * 2:g}"'
            patched = re.sub(r'viewBox="[^"]+"', new_vb, patched, count=1)

    # Verify data signature invariance on the patched SVG!
    data_preserved = True
    if patched != orig:
        with tempfile.NamedTemporaryFile("w", suffix=".svg", encoding="utf-8", delete=False) as tf:
            tf.write(patched)
            tmp_path = Path(tf.name)
        try:
            after_ir = load_svg(tmp_path)
            data_preserved = (
                after_ir.bar_values == ir.bar_values
                and after_ir.data_signature == ir.data_signature
                and not after_ir.parse_errors
            )
        finally:
            tmp_path.unlink(missing_ok=True)

    diff_lines = list(
        difflib.unified_diff(
            orig.splitlines(keepends=True),
            patched.splitlines(keepends=True),
            fromfile=f"a/{Path(ir.source_path).name}",
            tofile=f"b/{Path(ir.source_path).name}",
            n=2,
        )
    )
    return ("".join(diff_lines), data_preserved, patched)


def generate_visual_patches(
    ir: FigureIR,
    venue: VenueSpec,
    rules: list[RuleResult],
) -> dict[str, Any]:
    """Produce non-destructive style/layout patches and data-invariance attestation."""
    mpl_patch = build_matplotlib_style_patch(ir, venue)
    svg_diff, data_preserved, _ = build_svg_diff_patch(ir, venue)
    actionable = [r.fix for r in rules if r.status in ("FAIL", "WARNING") and r.fix]
    return {
        "matplotlib_rcparams": mpl_patch,
        "svg_diff": svg_diff,
        "data_preserved": data_preserved,
        "data_signature_before": ir.data_signature,
        "recommended_actions": actionable,
    }
