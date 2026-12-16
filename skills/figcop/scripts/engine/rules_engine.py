"""Twelve deterministic print-readiness and visual-honesty rules (`FIG-01`..`FIG-12`)."""

from __future__ import annotations

import math
import re
from typing import Iterable

from .models import (
    BBox,
    FigureIR,
    RuleResult,
    SEVERITY_CRITICAL,
    SEVERITY_HIGH,
    SEVERITY_INFO,
    SEVERITY_LOW,
    SEVERITY_MEDIUM,
    STATUS_FAIL,
    STATUS_NOT_RUN,
    STATUS_PASS,
    STATUS_UNKNOWN,
    STATUS_WARNING,
)
from .venue_specs import VenueSpec

BAD_COLORMAPS = {
    "jet",
    "jet_r",
    "rainbow",
    "rainbow_r",
    "hsv",
    "hsv_r",
    "gist_rainbow",
    "gist_rainbow_r",
    "nipy_spectral",
    "nipy_spectral_r",
    "spectral",
    "brg",
    "prism",
    "flag",
}

UNIT_HINT_RE = re.compile(
    r"(\([^)]+\)|\[[^\]]+\]|%|ms\b|sec\b|seconds?\b|mm\b|cm\b|hz\b|khz\b|ghz\b|mb\b|gb\b|tokens/s|fps|watt|joule)",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Color science helpers (WCAG 2.1, CIE L*a*b*, Brettel/Vienot CVD matrices)
# ---------------------------------------------------------------------------

def _srgb_to_linear(c: int) -> float:
    x = max(0.0, min(1.0, c / 255.0))
    return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4


def _linear_to_srgb(x: float) -> int:
    x = max(0.0, min(1.0, x))
    s = 12.92 * x if x <= 0.0031308 else 1.055 * (x ** (1.0 / 2.4)) - 0.055
    return max(0, min(255, round(s * 255.0)))


def relative_luminance(rgb: tuple[int, int, int]) -> float:
    """WCAG 2.1 relative luminance in [0.0, 1.0]."""
    r = _srgb_to_linear(rgb[0])
    g = _srgb_to_linear(rgb[1])
    b = _srgb_to_linear(rgb[2])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(c1: tuple[int, int, int], c2: tuple[int, int, int]) -> float:
    """WCAG 2.1 contrast ratio in [1.0, 21.0]."""
    l1 = relative_luminance(c1)
    l2 = relative_luminance(c2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def rgb_to_lab(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    """Convert sRGB (0..255) to CIE L*a*b* (D65)."""
    r = _srgb_to_linear(rgb[0])
    g = _srgb_to_linear(rgb[1])
    b = _srgb_to_linear(rgb[2])

    x = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047
    y = (0.2126729 * r + 0.7151522 * g + 0.0721750 * b) / 1.00000
    z = (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883

    def f(t: float) -> float:
        return t ** (1.0 / 3.0) if t > 0.008856 else (7.787 * t + 16.0 / 116.0)

    fx, fy, fz = f(x), f(y), f(z)
    L = 116.0 * fy - 16.0
    a = 500.0 * (fx - fy)
    b_val = 200.0 * (fy - fz)
    return (L, a, b_val)


def delta_e_lab(c1: tuple[int, int, int], c2: tuple[int, int, int]) -> float:
    l1, a1, b1 = rgb_to_lab(c1)
    l2, a2, b2 = rgb_to_lab(c2)
    return math.sqrt((l1 - l2) ** 2 + (a1 - a2) ** 2 + (b1 - b2) ** 2)


# Machado et al. (2009) severe (100%) CVD simulation matrices in linear sRGB
_DEUTERANOPIA_M = (
    (0.367322, 0.860646, -0.227968),
    (0.280085, 0.672501, 0.047413),
    (-0.011820, 0.042940, 0.968881),
)

_PROTANOPIA_M = (
    (0.152286, 1.052583, -0.204868),
    (0.114503, 0.786281, 0.099216),
    (-0.003882, -0.048116, 1.051998),
)

_TRITANOPIA_M = (
    (1.255528, -0.076749, -0.178779),
    (-0.078411, 0.930809, 0.147602),
    (0.004733, 0.691367, 0.303900),
)

_CVD_MATRICES = {
    "deuteranopia": _DEUTERANOPIA_M,
    "protanopia": _PROTANOPIA_M,
    "tritanopia": _TRITANOPIA_M,
}


def simulate_cvd(rgb: tuple[int, int, int], kind: str) -> tuple[int, int, int]:
    """Simulate deuteranopia, protanopia, or tritanopia on an sRGB tuple."""
    if kind not in _CVD_MATRICES:
        raise ValueError(f"Unknown CVD kind: {kind!r}")
    r = _srgb_to_linear(rgb[0])
    g = _srgb_to_linear(rgb[1])
    b = _srgb_to_linear(rgb[2])
    m = _CVD_MATRICES[kind]
    nr = m[0][0] * r + m[0][1] * g + m[0][2] * b
    ng = m[1][0] * r + m[1][1] * g + m[1][2] * b
    nb = m[2][0] * r + m[2][1] * g + m[2][2] * b
    return (_linear_to_srgb(nr), _linear_to_srgb(ng), _linear_to_srgb(nb))


def simulate_grayscale(rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    """Convert sRGB to perceptual grayscale sRGB using ITU-R BT.709."""
    y = relative_luminance(rgb)
    v = _linear_to_srgb(y)
    return (v, v, v)


def _rgb_hex(rgb: tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


# ---------------------------------------------------------------------------
# Individual Rules (FIG-01 .. FIG-12)
# ---------------------------------------------------------------------------

def _check_font_size(ir: FigureIR, venue: VenueSpec) -> RuleResult:
    if ir.parse_errors and ir.kind == "unknown":
        return RuleResult(
            "FIG-01",
            "Print-Scale Font Size",
            STATUS_UNKNOWN,
            SEVERITY_MEDIUM,
            "Unable to verify font size because target failed to parse.",
            evidence=ir.parse_errors[0],
        )
    if ir.kind == "png":
        return RuleResult(
            "FIG-01",
            "Print-Scale Font Size",
            STATUS_NOT_RUN,
            SEVERITY_INFO,
            "Raster PNG carries no vector font metadata; inspect contact sheet at 1:1 print width.",
            fix="Export figure as SVG or audit the generating Matplotlib script.",
        )

    if ir.kind == "svg":
        if not ir.texts or not ir.viewbox:
            return RuleResult(
                "FIG-01",
                "Print-Scale Font Size",
                STATUS_UNKNOWN,
                SEVERITY_LOW,
                "No <text> elements or viewBox found in SVG.",
            )
        vb_w = ir.viewbox[2]
        scale_pt_per_unit = (venue.width_mm / 25.4 * 72.0) / vb_w
        sized = [(t, t.font_size_raw * scale_pt_per_unit) for t in ir.texts]
        smallest_t, smallest_pt = min(sized, key=lambda x: x[1])
        tiny = [(t, pt) for t, pt in sized if pt < venue.fail_font_pt]
        warn = [(t, pt) for t, pt in sized if venue.fail_font_pt <= pt < venue.min_font_pt]

        if tiny:
            sample = ", ".join(f"'{t.text[:18]}' ({pt:.2f}pt)" for t, pt in tiny[:3])
            return RuleResult(
                "FIG-01",
                "Print-Scale Font Size",
                STATUS_FAIL,
                SEVERITY_CRITICAL,
                f"{len(tiny)} label(s) shrink below {venue.fail_font_pt:.1f}pt at {venue.width_mm:.1f} mm ({venue.venue_id}).",
                location=f"smallest='{smallest_t.text[:24]}'",
                evidence=f"Smallest effective font: {smallest_pt:.2f}pt; offenders: {sample}",
                fix=f"Increase SVG font-size by {venue.min_font_pt / max(0.5, smallest_pt):.2f}x or author directly at {venue.width_mm / 25.4:.2f} in width.",
                penalty=16,
            )
        if warn:
            sample = ", ".join(f"'{t.text[:18]}' ({pt:.2f}pt)" for t, pt in warn[:3])
            return RuleResult(
                "FIG-01",
                "Print-Scale Font Size",
                STATUS_WARNING,
                SEVERITY_MEDIUM,
                f"{len(warn)} label(s) fall between {venue.fail_font_pt:.1f}pt and {venue.min_font_pt:.1f}pt at {venue.width_mm:.1f} mm.",
                evidence=f"Borderline labels: {sample}",
                fix=f"Bump font sizes so every label renders >= {venue.min_font_pt:.1f}pt at {venue.width_mm:.1f} mm.",
                penalty=7,
            )
        return RuleResult(
            "FIG-01",
            "Print-Scale Font Size",
            STATUS_PASS,
            SEVERITY_INFO,
            f"All {len(sized)} text elements remain >= {smallest_pt:.2f}pt at {venue.width_mm:.1f} mm.",
            evidence=f"Smallest effective font: {smallest_pt:.2f}pt (min {venue.min_font_pt:.1f}pt).",
        )

    # Python Matplotlib AST
    if not ir.script_fontsizes:
        return RuleResult(
            "FIG-01",
            "Print-Scale Font Size",
            STATUS_WARNING,
            SEVERITY_MEDIUM,
            "No explicit font sizes found; Matplotlib defaults (10pt on 6.4 in figure) shrink to ~5.2pt in an 85 mm column.",
            fix="Set explicit rcParams['font.size'] >= 8 and figsize matching column width.",
            penalty=7,
        )
    fig_w_in = ir.script_figsize_in[0] if ir.script_figsize_in else 6.4
    target_in = venue.width_mm / 25.4
    scale = target_in / max(0.5, fig_w_in)
    scaled = [(ln, fsz * scale, ctx) for ln, fsz, ctx in ir.script_fontsizes]
    min_ln, min_pt, min_ctx = min(scaled, key=lambda x: x[1])
    if min_pt < venue.fail_font_pt:
        return RuleResult(
            "FIG-01",
            "Print-Scale Font Size",
            STATUS_FAIL,
            SEVERITY_CRITICAL,
            f"Matplotlib font shrinks to {min_pt:.2f}pt at {venue.width_mm:.1f} mm (figsize width {fig_w_in:.2f} in).",
            location=f"line {min_ln} ({min_ctx})",
            evidence=f"Scale factor {scale:.2f}x turns {min_pt / scale:.1f}pt into {min_pt:.2f}pt (< {venue.fail_font_pt:.1f}pt).",
            fix=f"Set figsize=({target_in:.2f}, ...) and font sizes >= {venue.min_font_pt:.1f}pt.",
            penalty=16,
        )
    if min_pt < venue.min_font_pt:
        return RuleResult(
            "FIG-01",
            "Print-Scale Font Size",
            STATUS_WARNING,
            SEVERITY_MEDIUM,
            f"Matplotlib font shrinks to {min_pt:.2f}pt at {venue.width_mm:.1f} mm.",
            location=f"line {min_ln} ({min_ctx})",
            fix=f"Increase font size or reduce figsize width to {target_in:.2f} in.",
            penalty=7,
        )
    return RuleResult(
        "FIG-01",
        "Print-Scale Font Size",
        STATUS_PASS,
        SEVERITY_INFO,
        f"Scaled Matplotlib fonts stay >= {min_pt:.2f}pt at {venue.width_mm:.1f} mm.",
    )


def _check_border_bleed(ir: FigureIR) -> RuleResult:
    if ir.kind == "python":
        return RuleResult(
            "FIG-02",
            "Border Bleed & Clipping",
            STATUS_NOT_RUN,
            SEVERITY_INFO,
            "Static Python AST cannot measure rendered glyph clipping.",
            fix="Pass --execute (with Matplotlib) or audit the exported SVG/PNG directly.",
        )
    if ir.kind == "png":
        if ir.parse_errors:
            return RuleResult("FIG-02", "Border Bleed & Clipping", STATUS_UNKNOWN, SEVERITY_MEDIUM, ir.parse_errors[0])
        if ir.raster_border_bleed_edges:
            return RuleResult(
                "FIG-02",
                "Border Bleed & Clipping",
                STATUS_FAIL,
                SEVERITY_HIGH,
                f"Foreground ink touches PNG canvas border on {', '.join(ir.raster_border_bleed_edges)} edge(s).",
                evidence=f"Clipped edges: {', '.join(ir.raster_border_bleed_edges)}",
                fix="Re-export with `bbox_inches='tight', pad_inches=0.05` or expand figure margins.",
                penalty=12,
            )
        return RuleResult(
            "FIG-02",
            "Border Bleed & Clipping",
            STATUS_PASS,
            SEVERITY_INFO,
            "All 4 PNG canvas margins are clean (no border bleed detected).",
        )

    if not ir.viewbox:
        return RuleResult("FIG-02", "Border Bleed & Clipping", STATUS_UNKNOWN, SEVERITY_LOW, "Missing SVG viewBox.")

    vx, vy, vw, vh = ir.viewbox
    clipped: list[str] = []
    for t in ir.texts:
        edges = t.bbox.outside_bounds(vx, vy, vw, vh, tol=0.5)
        if edges:
            clipped.append(f"text '{t.text[:20]}' clips {'/'.join(edges)}")
    if ir.legend_bbox:
        edges = ir.legend_bbox.outside_bounds(vx, vy, vw, vh, tol=0.5)
        if edges:
            clipped.append(f"legend box clips {'/'.join(edges)}")
    for g in ir.graphics:
        if g.role in ("bar", "series", "legend"):
            edges = g.bbox.outside_bounds(vx, vy, vw, vh, tol=0.5)
            if edges:
                clipped.append(f"{g.role} clips {'/'.join(edges)}")

    if clipped:
        return RuleResult(
            "FIG-02",
            "Border Bleed & Clipping",
            STATUS_FAIL,
            SEVERITY_HIGH,
            f"{len(clipped)} element(s) bleed outside the SVG viewBox ({vx:g},{vy:g},{vw:g},{vh:g}).",
            evidence="; ".join(clipped[:4]),
            fix="Expand SVG viewBox margins or re-export with `bbox_inches='tight'`.",
            penalty=12,
        )
    return RuleResult(
        "FIG-02",
        "Border Bleed & Clipping",
        STATUS_PASS,
        SEVERITY_INFO,
        "All text labels, legends, and plotted geometry stay inside the viewBox.",
    )


def _check_text_overlap(ir: FigureIR) -> RuleResult:
    if ir.kind != "svg":
        return RuleResult(
            "FIG-03",
            "Overlapping Text Labels",
            STATUS_NOT_RUN,
            SEVERITY_INFO,
            f"Text bounding-box collision check applies to vector SVG (got {ir.kind}).",
        )
    if len(ir.texts) < 2:
        return RuleResult(
            "FIG-03",
            "Overlapping Text Labels",
            STATUS_PASS,
            SEVERITY_INFO,
            "Fewer than 2 text labels present; no overlap possible.",
        )

    collisions: list[str] = []
    n = len(ir.texts)
    for i in range(n):
        a = ir.texts[i]
        for j in range(i + 1, n):
            b = ir.texts[j]
            inter = a.bbox.intersection_area(b.bbox)
            if inter <= 0.0:
                continue
            min_area = max(1.0, min(a.bbox.area, b.bbox.area))
            if inter / min_area > 0.12:
                collisions.append(f"'{a.text[:16]}' vs '{b.text[:16]}'")

    if collisions:
        return RuleResult(
            "FIG-03",
            "Overlapping Text Labels",
            STATUS_FAIL,
            SEVERITY_HIGH,
            f"{len(collisions)} pair(s) of text bounding boxes collide.",
            evidence="; ".join(collisions[:4]),
            fix="Rotate dense X-ticks 30-45 deg, thin tick frequency, or increase subplot padding.",
            penalty=12,
        )
    return RuleResult(
        "FIG-03",
        "Overlapping Text Labels",
        STATUS_PASS,
        SEVERITY_INFO,
        f"Checked {n} text bounding boxes; zero collisions.",
    )


def _check_axis_labels_and_units(ir: FigureIR) -> RuleResult:
    if ir.kind == "png":
        return RuleResult(
            "FIG-04",
            "Axis Labels & Unit Hints",
            STATUS_UNKNOWN,
            SEVERITY_LOW,
            "Raster PNG has no text layer to verify axis labels or physical units.",
            fix="Inspect the contact sheet manually to confirm X/Y labels include units.",
        )
    if ir.parse_errors and ir.kind == "unknown":
        return RuleResult("FIG-04", "Axis Labels & Unit Hints", STATUS_UNKNOWN, SEVERITY_LOW, ir.parse_errors[0])

    missing: list[str] = []
    if not ir.has_xlabel:
        missing.append("missing X-axis label")
    if not ir.has_ylabel:
        missing.append("missing Y-axis label")
    elif ir.ylabel_text and not UNIT_HINT_RE.search(ir.ylabel_text):
        missing.append(f"Y-axis label '{ir.ylabel_text}' has no unit hint (e.g. `(%)`, `(ms)`, `[s]`)")

    if missing:
        return RuleResult(
            "FIG-04",
            "Axis Labels & Unit Hints",
            STATUS_WARNING,
            SEVERITY_MEDIUM,
            "Candidate axis metadata gap: " + "; ".join(missing) + ".",
            evidence=f"xlabel={ir.xlabel_text!r}, ylabel={ir.ylabel_text!r}",
            fix="Add explicit axis titles with units, e.g. `Accuracy (%)` or `Latency (ms)`.",
            penalty=6,
        )
    return RuleResult(
        "FIG-04",
        "Axis Labels & Unit Hints",
        STATUS_PASS,
        SEVERITY_INFO,
        f"Both X ({ir.xlabel_text!r}) and Y ({ir.ylabel_text!r}) labels include clear units/metrics.",
    )


def _check_wcag_contrast(ir: FigureIR) -> RuleResult:
    if ir.parse_errors and not ir.texts and not ir.series_colors:
        return RuleResult("FIG-05", "WCAG 2.1 Luminance Contrast", STATUS_UNKNOWN, SEVERITY_MEDIUM, ir.parse_errors[0])

    low_text: list[str] = []
    for t in ir.texts:
        ratio = contrast_ratio(t.color, ir.bg_color)
        if ratio < 4.5:
            low_text.append(f"text '{t.text[:16]}' {_rgb_hex(t.color)} ({ratio:.2f}:1 < 4.5:1)")

    low_gfx: list[str] = []
    for name, rgb in ir.series_colors:
        ratio = contrast_ratio(rgb, ir.bg_color)
        if ratio < 3.0:
            low_gfx.append(f"{name} {_rgb_hex(rgb)} ({ratio:.2f}:1 < 3.0:1)")

    if not ir.texts and not ir.series_colors:
        return RuleResult(
            "FIG-05",
            "WCAG 2.1 Luminance Contrast",
            STATUS_NOT_RUN,
            SEVERITY_INFO,
            "No foreground text or series colors extracted to score against background.",
        )

    issues = low_text + low_gfx
    if issues:
        return RuleResult(
            "FIG-05",
            "WCAG 2.1 Luminance Contrast",
            STATUS_FAIL,
            SEVERITY_HIGH,
            f"{len(issues)} element(s) fail WCAG 2.1 contrast against background {_rgb_hex(ir.bg_color)}.",
            evidence="; ".join(issues[:4]),
            fix="Darken foreground labels to >= 4.5:1 (#1e293b) and chart strokes/bars to >= 3.0:1.",
            penalty=10,
        )
    return RuleResult(
        "FIG-05",
        "WCAG 2.1 Luminance Contrast",
        STATUS_PASS,
        SEVERITY_INFO,
        "All extracted text (>= 4.5:1) and graphical series (>= 3.0:1) pass WCAG 2.1 contrast.",
    )


def _check_colormap(ir: FigureIR) -> RuleResult:
    bad = [c for c in ir.colormaps if c.strip().lower() in BAD_COLORMAPS]
    if bad:
        return RuleResult(
            "FIG-06",
            "Perceptual Colormap Check",
            STATUS_FAIL,
            SEVERITY_HIGH,
            f"Non-perceptual rainbow/jet colormap detected: {', '.join(sorted(set(bad)))}.",
            evidence=f"Found cmap={bad[0]!r}",
            fix="Replace with a perceptually uniform colormap (`viridis`, `cividis`, or `plasma`).",
            penalty=12,
        )
    if ir.kind == "python" and not ir.colormaps:
        return RuleResult(
            "FIG-06",
            "Perceptual Colormap Check",
            STATUS_PASS,
            SEVERITY_INFO,
            "No jet/rainbow colormap arguments detected in script AST.",
        )
    return RuleResult(
        "FIG-06",
        "Perceptual Colormap Check",
        STATUS_PASS,
        SEVERITY_INFO,
        "No non-perceptual rainbow or jet colormap detected.",
    )


def _check_grayscale_collision(ir: FigureIR) -> RuleResult:
    if len(ir.series_colors) < 2:
        return RuleResult(
            "FIG-07",
            "Grayscale Luminance Separation",
            STATUS_NOT_RUN,
            SEVERITY_INFO,
            "Fewer than 2 distinct series colors; grayscale collision check skipped.",
        )

    collisions: list[str] = []
    warnings: list[str] = []
    min_dl = 999.0
    cols = ir.series_colors
    for i in range(len(cols)):
        n1, c1 = cols[i]
        L1 = rgb_to_lab(c1)[0]
        for j in range(i + 1, len(cols)):
            n2, c2 = cols[j]
            L2 = rgb_to_lab(c2)[0]
            dl = abs(L1 - L2)
            min_dl = min(min_dl, dl)
            if dl < 10.0:
                collisions.append(f"{n1} ({_rgb_hex(c1)}, L*={L1:.1f}) vs {n2} ({_rgb_hex(c2)}, L*={L2:.1f}) -> dL*={dl:.1f}")
            elif dl < 15.0:
                warnings.append(f"{n1} vs {n2} (dL*={dl:.1f})")

    if collisions:
        return RuleResult(
            "FIG-07",
            "Grayscale Luminance Separation",
            STATUS_FAIL,
            SEVERITY_HIGH,
            f"{len(collisions)} series pair(s) collapse to indistinguishable grays in B&W print (dL* < 10).",
            evidence="; ".join(collisions[:3]),
            fix="Pair hue changes with luminance steps and distinct hatching/markers/line styles.",
            penalty=10,
        )
    if warnings:
        return RuleResult(
            "FIG-07",
            "Grayscale Luminance Separation",
            STATUS_WARNING,
            SEVERITY_LOW,
            f"Narrow grayscale luminance margin (10 <= dL* < 15): {'; '.join(warnings[:2])}.",
            fix="Add distinct line dashes or bar hatching so B&W reviewers can separate series.",
            penalty=4,
        )
    return RuleResult(
        "FIG-07",
        "Grayscale Luminance Separation",
        STATUS_PASS,
        SEVERITY_INFO,
        f"All series maintain >= {min_dl:.1f} L* grayscale luminance separation.",
    )


def _check_cvd_collision(ir: FigureIR) -> RuleResult:
    if len(ir.series_colors) < 2:
        return RuleResult(
            "FIG-08",
            "Color-Vision Deficiency (CVD)",
            STATUS_NOT_RUN,
            SEVERITY_INFO,
            "Fewer than 2 distinct series colors; CVD collision check skipped.",
        )

    failures: list[str] = []
    min_de = 999.0
    cols = ir.series_colors
    for i in range(len(cols)):
        n1, c1 = cols[i]
        for j in range(i + 1, len(cols)):
            n2, c2 = cols[j]
            de_orig = delta_e_lab(c1, c2)
            if de_orig < 8.0:
                continue  # already near-identical base colors
            simulated = {
                kind: delta_e_lab(simulate_cvd(c1, kind), simulate_cvd(c2, kind))
                for kind in ("deuteranopia", "protanopia", "tritanopia")
            }
            mode, worst = min(simulated.items(), key=lambda item: item[1])
            min_de = min(min_de, worst)
            if worst < 16.0:
                failures.append(
                    f"{n1} ({_rgb_hex(c1)}) vs {n2} ({_rgb_hex(c2)}) collapse under {mode} (dE={worst:.1f})"
                )

    if failures:
        return RuleResult(
            "FIG-08",
            "Color-Vision Deficiency (CVD)",
            STATUS_FAIL,
            SEVERITY_CRITICAL,
            f"{len(failures)} series pair(s) collide under deuteranopia/protanopia/tritanopia simulation.",
            evidence="; ".join(failures[:3]),
            fix="Switch to the Okabe-Ito palette (#0072B2, #D55E00, #009E73, #CC79A7) plus markers/hatching.",
            penalty=14,
        )
    return RuleResult(
        "FIG-08",
        "Color-Vision Deficiency (CVD)",
        STATUS_PASS,
        SEVERITY_INFO,
        f"Series remain separable under deuteranopia, protanopia & tritanopia (min simulated dE={min_de:.1f}).",
    )


def _check_bar_baseline(ir: FigureIR, *, allow_nonzero_bar: bool) -> RuleResult:
    if not ir.has_bar_chart:
        return RuleResult(
            "FIG-09",
            "Bar-Chart Zero Baseline",
            STATUS_NOT_RUN,
            SEVERITY_INFO,
            "No bar chart detected.",
        )
    if ir.bar_baseline_nonzero:
        if allow_nonzero_bar:
            return RuleResult(
                "FIG-09",
                "Bar-Chart Zero Baseline",
                STATUS_PASS,
                SEVERITY_INFO,
                f"Non-zero bar baseline (y_min={ir.bar_ylim_min}) explicitly allowed via `--allow-nonzero-bar`.",
            )
        return RuleResult(
            "FIG-09",
            "Bar-Chart Zero Baseline",
            STATUS_WARNING,
            SEVERITY_MEDIUM,
            f"Truncated bar-chart Y-axis starts at {ir.bar_ylim_min} (> 0), visually exaggerating bar differences.",
            evidence=f"Detected bar baseline y_min={ir.bar_ylim_min}",
            fix="Start bar charts at 0, switch to a dot/lollipop plot, or pass `--allow-nonzero-bar` if intentional.",
            penalty=8,
        )
    return RuleResult(
        "FIG-09",
        "Bar-Chart Zero Baseline",
        STATUS_PASS,
        SEVERITY_INFO,
        "Bar chart Y-axis starts cleanly at zero.",
    )


def _normalize_metric(label: str) -> str:
    cleaned = re.sub(r"\([^)]*\)|\[[^\]]*\]", "", label or "").strip().lower()
    return re.sub(r"\s+", " ", cleaned)


def _check_subplot_ylims(ir: FigureIR) -> RuleResult:
    with_lim = [s for s in ir.subplots if s.ylim is not None]
    if len(with_lim) < 2:
        return RuleResult(
            "FIG-10",
            "Shared-Metric Subplot Y-Limits",
            STATUS_NOT_RUN,
            SEVERITY_INFO,
            "Fewer than 2 subplots with explicit Y-limits.",
        )

    groups: dict[str, list] = {}
    for sp in with_lim:
        key = _normalize_metric(sp.metric_hint or sp.ylabel) or "__default__"
        groups.setdefault(key, []).append(sp)

    mismatches: list[str] = []
    for key, sps in groups.items():
        if len(sps) < 2:
            continue
        lims = {sp.ylim for sp in sps}
        if len(lims) > 1:
            desc = ", ".join(f"{sp.name}: {sp.ylim}" for sp in sps)
            mismatches.append(f"metric '{key}' uses inconsistent Y-limits ({desc})")

    if mismatches:
        return RuleResult(
            "FIG-10",
            "Shared-Metric Subplot Y-Limits",
            STATUS_WARNING,
            SEVERITY_MEDIUM,
            "Shared-metric subplots use inconsistent Y-axis scales.",
            evidence="; ".join(mismatches),
            fix="Set `sharey=True` or apply identical `ylim(...)` across panels measuring the same metric.",
            penalty=7,
        )
    return RuleResult(
        "FIG-10",
        "Shared-Metric Subplot Y-Limits",
        STATUS_PASS,
        SEVERITY_INFO,
        "Shared-metric subplots use consistent Y-limits.",
    )


def _check_legend_occlusion(ir: FigureIR) -> RuleResult:
    if ir.kind == "python":
        if ir.metadata.get("legend_loc") == "center":
            return RuleResult(
                "FIG-11",
                "Legend Data Occlusion",
                STATUS_WARNING,
                SEVERITY_MEDIUM,
                "Legend uses `loc='center'` over a bar chart, risking data occlusion.",
                fix="Place legend outside the axes (`bbox_to_anchor=(0.5, 1.02), loc='lower center'`).",
                penalty=6,
            )
        return RuleResult(
            "FIG-11",
            "Legend Data Occlusion",
            STATUS_NOT_RUN,
            SEVERITY_INFO,
            "Static Python AST cannot measure legend geometry overlap.",
        )
    if ir.kind != "svg":
        return RuleResult(
            "FIG-11",
            "Legend Data Occlusion",
            STATUS_NOT_RUN,
            SEVERITY_INFO,
            "Legend bounding-box occlusion check applies to vector SVG.",
        )
    if ir.legend_bbox is None:
        return RuleResult(
            "FIG-11",
            "Legend Data Occlusion",
            STATUS_NOT_RUN,
            SEVERITY_INFO,
            "No explicit legend box detected in SVG.",
        )

    occluded: list[str] = []
    for g in ir.graphics:
        if g.role not in ("bar", "series", "marker"):
            continue
        area = ir.legend_bbox.intersection_area(g.bbox)
        if area > 4.0:
            occluded.append(f"{g.role} '{g.label or g.kind}' ({area:.0f} px^2 overlap)")

    if occluded:
        return RuleResult(
            "FIG-11",
            "Legend Data Occlusion",
            STATUS_FAIL,
            SEVERITY_HIGH,
            f"Legend box overlaps {len(occluded)} plotted data element(s).",
            evidence="; ".join(occluded[:4]),
            fix="Move the legend into whitespace above the plot (`ncol=2` header) or outside the right margin.",
            penalty=11,
        )
    return RuleResult(
        "FIG-11",
        "Legend Data Occlusion",
        STATUS_PASS,
        SEVERITY_INFO,
        "Legend box sits clear of all plotted bars, lines, and markers.",
    )


def _check_effective_dpi(ir: FigureIR, venue: VenueSpec) -> RuleResult:
    if ir.kind == "svg":
        return RuleResult(
            "FIG-12",
            "Effective Print DPI",
            STATUS_NOT_RUN,
            SEVERITY_INFO,
            "Vector SVG scales cleanly to infinite DPI; raster DPI threshold skipped.",
        )
    if ir.kind == "png":
        if not ir.width_px:
            return RuleResult("FIG-12", "Effective Print DPI", STATUS_UNKNOWN, SEVERITY_MEDIUM, "PNG width could not be parsed.")
        target_in = venue.width_mm / 25.4
        eff_dpi = ir.width_px / target_in
        if eff_dpi < venue.min_dpi:
            return RuleResult(
                "FIG-12",
                "Effective Print DPI",
                STATUS_FAIL,
                SEVERITY_CRITICAL,
                f"Effective print resolution is {eff_dpi:.1f} DPI at {venue.width_mm:.1f} mm (< {venue.min_dpi} DPI required).",
                evidence=f"PNG width={int(ir.width_px)}px / {target_in:.2f}in = {eff_dpi:.1f} DPI (required >= {math.ceil(target_in * venue.min_dpi)}px).",
                fix=f"Re-export at >= {venue.min_dpi} DPI (at least {math.ceil(target_in * venue.min_dpi)} px wide) or switch to vector PDF/SVG.",
                penalty=18,
            )
        return RuleResult(
            "FIG-12",
            "Effective Print DPI",
            STATUS_PASS,
            SEVERITY_INFO,
            f"Effective print resolution is {eff_dpi:.1f} DPI at {venue.width_mm:.1f} mm (>= {venue.min_dpi} DPI).",
        )

    if ir.kind == "python":
        if ir.script_dpi is None:
            return RuleResult(
                "FIG-12",
                "Effective Print DPI",
                STATUS_WARNING,
                SEVERITY_MEDIUM,
                "Script does not pass `dpi=300` to `savefig(...)`; Matplotlib defaults to 100 DPI for raster exports.",
                fix="Pass `dpi=300, bbox_inches='tight'` to `plt.savefig(...)` or export `.pdf`/`.svg`.",
                penalty=8,
            )
        if ir.script_dpi < venue.min_dpi:
            return RuleResult(
                "FIG-12",
                "Effective Print DPI",
                STATUS_FAIL,
                SEVERITY_HIGH,
                f"Script exports at dpi={ir.script_dpi:g} (< {venue.min_dpi} DPI).",
                fix=f"Set `savefig(..., dpi={venue.min_dpi})`.",
                penalty=15,
            )
        return RuleResult(
            "FIG-12",
            "Effective Print DPI",
            STATUS_PASS,
            SEVERITY_INFO,
            f"Script specifies dpi={ir.script_dpi:g} (>= {venue.min_dpi} DPI).",
        )

    return RuleResult(
        "FIG-12",
        "Effective Print DPI",
        STATUS_UNKNOWN,
        SEVERITY_LOW,
        "Unknown figure format.",
    )


def score_and_verdict(rules: Iterable[RuleResult]) -> tuple[int, str, str]:
    """Compute Print Readiness Score (0-100) and production-editor verdict."""
    penalty = sum(r.penalty for r in rules)
    score = max(0, min(100, 100 - penalty))
    if score >= 90:
        return (
            score,
            "Press-Ready",
            "Remarkable. Even my 85 mm brass ruler and 1998 grayscale laser printer found nothing to complain about.",
        )
    if score >= 75:
        return (
            score,
            "Minor Galley Edits",
            "Readable from across the desk, though a grumpy reviewer with bifocals will still circle a warning.",
        )
    if score >= 50:
        return (
            score,
            "Desk-Reject Hazard",
            "Shrinking this into a single column turns half the labels into decorative dust.",
        )
    return (
        score,
        "Crime Scene on Paper",
        "Do not send this to typesetters. It looks like a rainbow exploded inside a magnifying glass.",
    )


def evaluate_rules(
    ir: FigureIR,
    venue: VenueSpec,
    *,
    allow_nonzero_bar: bool = False,
) -> tuple[list[RuleResult], int, str, str]:
    """Run all 12 deterministic checks and return (rules, score, verdict, quip)."""
    rules = [
        _check_font_size(ir, venue),
        _check_border_bleed(ir),
        _check_text_overlap(ir),
        _check_axis_labels_and_units(ir),
        _check_wcag_contrast(ir),
        _check_colormap(ir),
        _check_grayscale_collision(ir),
        _check_cvd_collision(ir),
        _check_bar_baseline(ir, allow_nonzero_bar=allow_nonzero_bar),
        _check_subplot_ylims(ir),
        _check_legend_occlusion(ir),
        _check_effective_dpi(ir, venue),
    ]
    score, verdict, quip = score_and_verdict(rules)
    return rules, score, verdict, quip
