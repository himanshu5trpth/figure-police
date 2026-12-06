"""Generate 4-panel print-proof contact sheets (Pillow PNG + pure-SVG fallback)."""

from __future__ import annotations

import base64
import html
import io
from pathlib import Path
from typing import Any

from .models import BBox, FigureIR, RuleResult
from .rules_engine import simulate_cvd, simulate_grayscale
from .venue_specs import VenueSpec

try:
    from PIL import Image, ImageDraw, ImageFont  # type: ignore

    HAS_PILLOW = True
except Exception:
    Image = None  # type: ignore
    ImageDraw = None  # type: ignore
    ImageFont = None  # type: ignore
    HAS_PILLOW = False


def _load_font(size: int) -> Any:
    if not HAS_PILLOW or ImageFont is None:
        return None
    for p in (
        "C:/Windows/Fonts/consola.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if Path(p).is_file():
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                pass
    return ImageFont.load_default()


def _rasterize_ir_panel(ir: FigureIR, panel_w: int, panel_h: int) -> Any:
    """Create an RGB Pillow image representing the target figure."""
    if ir.kind == "png" and Path(ir.source_path).is_file():
        with Image.open(ir.source_path) as im:
            rgb = im.convert("RGB")
            canvas = Image.new("RGB", (panel_w, panel_h), (255, 255, 255))
            ratio = min(panel_w / max(1, rgb.width), panel_h / max(1, rgb.height))
            nw = max(1, int(rgb.width * ratio))
            nh = max(1, int(rgb.height * ratio))
            resized = rgb.resize((nw, nh))
            canvas.paste(resized, ((panel_w - nw) // 2, (panel_h - nh) // 2))
            return canvas

    img = Image.new("RGB", (panel_w, panel_h), ir.bg_color or (255, 255, 255))
    draw = ImageDraw.Draw(img)

    if ir.kind == "svg" and ir.viewbox:
        vx, vy, vw, vh = ir.viewbox
        sx = panel_w / max(1.0, vw)
        sy = panel_h / max(1.0, vh)

        def map_x(x: float) -> float:
            return (x - vx) * sx

        def map_y(y: float) -> float:
            return (y - vy) * sy

        for g in ir.graphics:
            if g.kind == "rect":
                x1, y1 = map_x(g.bbox.x), map_y(g.bbox.y)
                x2, y2 = map_x(g.bbox.x2), map_y(g.bbox.y2)
                draw.rectangle((x1, y1, x2, y2), fill=g.fill, outline=g.stroke)
            elif g.kind in ("polyline", "polygon") and len(g.points) >= 2:
                pts = [(map_x(px), map_y(py)) for px, py in g.points]
                if g.kind == "polygon" and g.fill:
                    draw.polygon(pts, fill=g.fill, outline=g.stroke)
                else:
                    draw.line(pts, fill=g.stroke or (30, 41, 59), width=max(1, round(2 * sx)))
            elif g.kind == "circle":
                x1, y1 = map_x(g.bbox.x), map_y(g.bbox.y)
                x2, y2 = map_x(g.bbox.x2), map_y(g.bbox.y2)
                draw.ellipse((x1, y1, x2, y2), fill=g.fill, outline=g.stroke)

        for t in ir.texts:
            px = map_x(t.bbox.x)
            py = map_y(t.bbox.y)
            fsize = max(7, min(28, int(t.font_size_raw * min(sx, sy))))
            draw.text((px, py), t.text[:32], fill=t.color, font=_load_font(fsize))
        return img

    # Python Matplotlib AST schematic preview
    draw.rectangle((14, 14, panel_w - 14, panel_h - 14), outline=(148, 163, 184), width=2)
    f_head = _load_font(13)
    draw.text((24, 24), f"AST Schematic: {Path(ir.source_path).name}", fill=(15, 23, 42), font=f_head)
    colors = ir.series_colors or [("series-1", (31, 119, 180)), ("series-2", (214, 39, 40))]
    bar_w = max(22, (panel_w - 100) // max(1, len(colors) * 2))
    bx = 54
    for idx, (name, col) in enumerate(colors[:5]):
        bh = int((panel_h - 90) * (0.45 + 0.12 * ((idx * 2 + 1) % 4)))
        y1 = panel_h - 40 - bh
        draw.rectangle((bx, y1, bx + bar_w, panel_h - 40), fill=col, outline=(30, 41, 59))
        draw.text((bx, panel_h - 34), name[:8], fill=(51, 65, 85), font=_load_font(10))
        bx += bar_w + 18
    return img


def _apply_pixel_transform(img: Any, mode: str) -> Any:
    rgb = img.convert("RGB")
    w, h = rgb.size
    src = rgb.get_flattened_data() if hasattr(rgb, "get_flattened_data") else rgb.getdata()
    if mode == "grayscale":
        out_px = [simulate_grayscale(px) for px in src]
    elif mode == "deuteranopia":
        cache: dict[tuple[int, int, int], tuple[int, int, int]] = {}
        out_px = []
        for px in src:
            res = cache.get(px)
            if res is None:
                res = simulate_cvd(px, "deuteranopia")
                cache[px] = res
            out_px.append(res)
    else:
        return rgb
    out = Image.new("RGB", (w, h))
    out.putdata(out_px)
    return out


def _annotate_bboxes(base: Any, ir: FigureIR) -> Any:
    img = base.copy()
    draw = ImageDraw.Draw(img)
    w, h = img.size
    if ir.kind == "svg" and ir.viewbox:
        vx, vy, vw, vh = ir.viewbox
        sx = w / max(1.0, vw)
        sy = h / max(1.0, vh)

        def map_box(b: BBox) -> tuple[float, float, float, float]:
            return (
                (b.x - vx) * sx,
                (b.y - vy) * sy,
                (b.x2 - vx) * sx,
                (b.y2 - vy) * sy,
            )

        for t in ir.texts:
            clipped = bool(t.bbox.outside_bounds(vx, vy, vw, vh, tol=0.5))
            col = (239, 68, 68) if clipped else (14, 165, 233)
            draw.rectangle(map_box(t.bbox), outline=col, width=2)
        if ir.legend_bbox:
            draw.rectangle(map_box(ir.legend_bbox), outline=(245, 158, 11), width=2)
    else:
        # Highlight outer margin border for raster/script
        col = (239, 68, 68) if ir.raster_border_bleed_edges else (16, 185, 129)
        draw.rectangle((2, 2, w - 3, h - 3), outline=col, width=3)
    return img


def render_svg_proof_markup(ir: FigureIR, venue: VenueSpec) -> str:
    """Pure-stdlib 4-panel SVG proof fallback when Pillow is unavailable."""
    w, h = 420, 260
    svg_body = ""
    if ir.kind == "svg" and ir.raw_svg_text:
        inner = ir.raw_svg_text
        # Strip xml decl if present
        if "<?xml" in inner:
            inner = inner.split("?>", 1)[-1]
        svg_body = inner
    elif ir.raw_data_uri:
        svg_body = f'<image href="{ir.raw_data_uri}" width="{w}" height="{h}" preserveAspectRatio="xMidYMid meet"/>'
    else:
        svg_body = (
            f'<svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg">'
            f'<rect width="{w}" height="{h}" fill="#ffffff"/>'
            f'<text x="20" y="40" font-size="16" fill="#0f172a">AST Preview: {html.escape(Path(ir.source_path).name)}</text>'
            f'</svg>'
        )

    panels = [
        ("1. Actual Print Width", ""),
        ("2. Grayscale Sim", "filter: grayscale(100%);"),
        ("3. Deuteranopia Sim", "filter: url(#figcop-deut);"),
        ("4. Margin & BBox Guide", ""),
    ]
    cards: list[str] = []
    for title, style_css in panels:
        overlay = ""
        if "Margin" in title and ir.kind == "svg" and ir.viewbox:
            vx, vy, vw, vh = ir.viewbox
            rects = []
            for t in ir.texts:
                col = "#ef4444" if t.bbox.outside_bounds(vx, vy, vw, vh) else "#0ea5e9"
                rects.append(
                    f'<rect x="{t.bbox.x:.1f}" y="{t.bbox.y:.1f}" width="{t.bbox.w:.1f}" height="{t.bbox.h:.1f}" '
                    f'fill="none" stroke="{col}" stroke-width="2" stroke-dasharray="4 2"/>'
                )
            if ir.legend_bbox:
                lb = ir.legend_bbox
                rects.append(
                    f'<rect x="{lb.x:.1f}" y="{lb.y:.1f}" width="{lb.w:.1f}" height="{lb.h:.1f}" '
                    f'fill="none" stroke="#f59e0b" stroke-width="2"/>'
                )
            overlay = (
                f'<svg viewBox="{vx} {vy} {vw} {vh}" '
                f'style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none;">'
                + "".join(rects)
                + "</svg>"
            )
        cards.append(
            f'<div class="proof-card"><div class="proof-label">{html.escape(title)} ({venue.width_mm:.0f} mm)</div>'
            f'<div class="proof-stage" style="{style_css}">{svg_body}{overlay}</div></div>'
        )
    return (
        '<svg width="0" height="0" style="position:absolute"><defs>'
        '<filter id="figcop-deut"><feColorMatrix type="matrix" values="'
        '0.367 0.861 -0.228 0 0  0.280 0.673 0.047 0 0  -0.012 0.043 0.969 0 0  0 0 0 1 0"/>'
        '</filter></defs></svg>'
        f'<div class="proof-grid">{"".join(cards)}</div>'
    )


def generate_contact_sheet(
    ir: FigureIR,
    venue: VenueSpec,
    rules: list[RuleResult],
    *,
    output_dir: Path | None = None,
    dry_run: bool = False,
    allow_pillow: bool = True,
) -> dict[str, str]:
    """Generate 4-panel contact sheet PNG (via Pillow) or SVG proof fallback.

    Returns dict with keys: `mode`, `path` (if written), `data_uri` (base64 PNG or empty).
    """
    stem = Path(ir.source_path).stem or "figure"
    result: dict[str, str] = {"mode": "svg-fallback", "path": "", "data_uri": ""}

    if allow_pillow and HAS_PILLOW and Image is not None:
        pw, ph = 420, 270
        pad = 18
        header_h = 54
        title_h = 26
        total_w = pw * 2 + pad * 3
        total_h = header_h + (ph + title_h) * 2 + pad * 3

        sheet = Image.new("RGB", (total_w, total_h), (15, 23, 42))
        draw = ImageDraw.Draw(sheet)
        f_main = _load_font(16)
        f_sub = _load_font(13)

        fail_cnt = sum(1 for r in rules if r.status == "FAIL")
        warn_cnt = sum(1 for r in rules if r.status == "WARNING")
        draw.text(
            (pad, 14),
            f"Figure Police Contact Sheet | {Path(ir.source_path).name} | {venue.venue_id} ({venue.width_mm:.1f} mm) | {fail_cnt} FAIL, {warn_cnt} WARN",
            fill=(241, 245, 249),
            font=f_main,
        )
        # Draw millimeter ruler bar
        rx1, rx2, ry = pad, pad + pw, 42
        draw.line((rx1, ry, rx2, ry), fill=(56, 189, 248), width=2)
        for tick in range(0, 6):
            tx = rx1 + int((pw * tick) / 5)
            mm_val = (venue.width_mm * tick) / 5.0
            draw.line((tx, ry - 5, tx, ry + 5), fill=(56, 189, 248), width=2)
            draw.text((tx + 3, ry - 12), f"{mm_val:.0f}mm", fill=(125, 211, 252), font=_load_font(10))

        base_panel = _rasterize_ir_panel(ir, pw, ph)
        panels = [
            (f"1. Actual Print Width ({venue.width_mm:.0f} mm)", base_panel),
            ("2. Grayscale Printer Sim", _apply_pixel_transform(base_panel, "grayscale")),
            ("3. Deuteranopia Sim", _apply_pixel_transform(base_panel, "deuteranopia")),
            ("4. Citation Bounding Boxes", _annotate_bboxes(base_panel, ir)),
        ]

        coords = [
            (pad, header_h + pad),
            (pad * 2 + pw, header_h + pad),
            (pad, header_h + pad * 2 + ph + title_h),
            (pad * 2 + pw, header_h + pad * 2 + ph + title_h),
        ]
        for (label, pimg), (px, py) in zip(panels, coords):
            draw.rectangle((px - 1, py - 1, px + pw + 1, py + title_h + ph + 1), outline=(51, 65, 85), width=1)
            draw.rectangle((px, py, px + pw, py + title_h), fill=(30, 41, 59))
            draw.text((px + 10, py + 6), label, fill=(226, 232, 240), font=f_sub)
            sheet.paste(pimg, (px, py + title_h))

        buf = io.BytesIO()
        sheet.save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        result["mode"] = "pillow-png"
        result["data_uri"] = f"data:image/png;base64,{b64}"

        if output_dir is not None:
            out_path = output_dir / f"{stem}-contact-sheet.png"
            result["path"] = str(out_path)
            if not dry_run:
                output_dir.mkdir(parents=True, exist_ok=True)
                out_path.write_bytes(buf.getvalue())
        return result

    # Zero-dependency pure-SVG proof HTML fallback
    if output_dir is not None:
        out_path = output_dir / f"{stem}-contact-sheet.html"
        result["path"] = str(out_path)
        if not dry_run:
            output_dir.mkdir(parents=True, exist_ok=True)
            markup = (
                "<!DOCTYPE html><html><head><meta charset='utf-8'>"
                "<style>body{background:#0b1120;color:#e2e8f0;font-family:system-ui;padding:24px;}"
                ".proof-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:16px;max-width:960px;}"
                ".proof-card{background:#111827;border:1px solid #334155;border-radius:8px;overflow:hidden;}"
                ".proof-label{padding:8px 12px;background:#1e293b;font-size:13px;font-weight:600;}"
                ".proof-stage{position:relative;background:#fff;padding:8px;height:260px;display:flex;align-items:center;justify-content:center;}"
                ".proof-stage svg{max-width:100%;max-height:100%;}</style></head><body>"
                f"<h2>Figure Police Contact Sheet (Stdlib SVG Proof) — {html.escape(Path(ir.source_path).name)}</h2>"
                + render_svg_proof_markup(ir, venue)
                + "</body></html>"
            )
            out_path.write_text(markup, encoding="utf-8")
    return result
