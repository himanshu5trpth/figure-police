"""Zero-dependency loaders for SVG, PNG, and Python Matplotlib figure scripts.

Optional accelerators:
- Pillow (`PIL.Image`) upgrades PNG pixel decoding when installed.
- Matplotlib (`Agg`) enables optional `--execute` rendering of `.py` plot scripts.
All core parsing works with Python 3.10+ standard library only.
"""

from __future__ import annotations

import ast
import base64
import hashlib
import math
import os
import re
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path
from typing import Any

from .models import BBox, FigureIR, GraphicElement, SubplotInfo, TextElement

try:
    from PIL import Image as _PILImage  # type: ignore

    HAS_PILLOW = True
except Exception:
    _PILImage = None
    HAS_PILLOW = False

try:
    import matplotlib  # type: ignore  # noqa: F401

    HAS_MATPLOTLIB = True
except Exception:
    HAS_MATPLOTLIB = False


NAMED_COLORS: dict[str, tuple[int, int, int]] = {
    "black": (0, 0, 0),
    "white": (255, 255, 255),
    "red": (255, 0, 0),
    "green": (0, 128, 0),
    "lime": (0, 255, 0),
    "blue": (0, 0, 255),
    "yellow": (255, 255, 0),
    "cyan": (0, 255, 255),
    "magenta": (255, 0, 255),
    "gray": (128, 128, 128),
    "grey": (128, 128, 128),
    "lightgray": (211, 211, 211),
    "lightgrey": (211, 211, 211),
    "darkgray": (169, 169, 169),
    "silver": (192, 192, 192),
    "orange": (255, 165, 0),
    "purple": (128, 0, 128),
    "pink": (255, 192, 203),
    "brown": (165, 42, 42),
    "navy": (0, 0, 128),
    "teal": (0, 128, 128),
    "olive": (128, 128, 0),
    "maroon": (128, 0, 0),
    "crimson": (220, 20, 60),
    "forestgreen": (34, 139, 34),
    "darkgreen": (0, 100, 0),
    "darkred": (139, 0, 0),
    "royalblue": (65, 105, 225),
    "steelblue": (70, 130, 180),
    "dodgerblue": (30, 144, 255),
    "tomato": (255, 99, 71),
    "coral": (255, 127, 80),
    "gold": (255, 215, 0),
    "indigo": (75, 0, 130),
    "violet": (238, 130, 238),
    "slategray": (112, 128, 144),
    "tab:blue": (31, 119, 180),
    "tab:orange": (255, 127, 14),
    "tab:green": (44, 160, 44),
    "tab:red": (214, 39, 40),
    "tab:purple": (148, 103, 189),
    "tab:brown": (140, 86, 75),
    "tab:pink": (227, 119, 194),
    "tab:gray": (127, 127, 127),
    "tab:olive": (188, 189, 34),
    "tab:cyan": (23, 190, 207),
    "c0": (31, 119, 180),
    "c1": (255, 127, 14),
    "c2": (44, 160, 44),
    "c3": (214, 39, 40),
    "c4": (148, 103, 189),
    "r": (255, 0, 0),
    "g": (0, 128, 0),
    "b": (0, 0, 255),
    "k": (0, 0, 0),
    "w": (255, 255, 255),
    "c": (0, 191, 191),
    "m": (191, 0, 191),
    "y": (191, 191, 0),
}


def parse_color(val: str | None) -> tuple[int, int, int] | None:
    """Parse hex, rgb(), or named CSS/Matplotlib color into an RGB tuple."""
    if not val:
        return None
    s = val.strip().lower()
    if s in ("none", "transparent", "inherit", "currentcolor"):
        return None
    if s.startswith("#"):
        hex_part = s[1:]
        if len(hex_part) == 3:
            r = int(hex_part[0] * 2, 16)
            g = int(hex_part[1] * 2, 16)
            b = int(hex_part[2] * 2, 16)
            return (r, g, b)
        if len(hex_part) in (6, 8):
            try:
                r = int(hex_part[0:2], 16)
                g = int(hex_part[2:4], 16)
                b = int(hex_part[4:6], 16)
                return (r, g, b)
            except ValueError:
                return None
    m = re.match(r"rgba?\(\s*([0-9.]+%?)\s*,\s*([0-9.]+%?)\s*,\s*([0-9.]+%?)", s)
    if m:
        out = []
        for comp in m.groups():
            if comp.endswith("%"):
                out.append(max(0, min(255, round(float(comp[:-1]) * 2.55))))
            else:
                out.append(max(0, min(255, round(float(comp)))))
        return (out[0], out[1], out[2])
    return NAMED_COLORS.get(s)


def _parse_length(val: str | None, default: float = 0.0) -> float:
    if not val:
        return default
    s = val.strip().lower()
    m = re.match(r"^(-?[0-9]+(?:\.[0-9]+)?)(px|pt|mm|cm|in|em|%)?$", s)
    if not m:
        return default
    num = float(m.group(1))
    unit = m.group(2) or "px"
    if unit == "px":
        return num
    if unit == "pt":
        return num * (96.0 / 72.0)
    if unit == "in":
        return num * 96.0
    if unit == "mm":
        return num * (96.0 / 25.4)
    if unit == "cm":
        return num * (96.0 / 2.54)
    if unit == "em":
        return num * 12.0
    return num


def _parse_font_size(val: str | None, default: float = 12.0) -> float:
    if not val:
        return default
    s = val.strip().lower()
    m = re.match(r"^([0-9]+(?:\.[0-9]+)?)(px|pt|mm|cm|in|em)?$", s)
    if not m:
        return default
    num = float(m.group(1))
    unit = m.group(2) or "px"
    # In SVG user space (96 px/in vs 72 pt/in), convert pt -> user units so viewBox scaling is consistent
    if unit == "pt":
        return num * (96.0 / 72.0)
    if unit == "mm":
        return num * (96.0 / 25.4)
    if unit == "in":
        return num * 96.0
    if unit == "em":
        return num * 12.0
    return num


def _parse_style(style_str: str | None) -> dict[str, str]:
    if not style_str:
        return {}
    out: dict[str, str] = {}
    for item in style_str.split(";"):
        if ":" in item:
            k, v = item.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def _strip_ns(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _parse_transform(
    transform_str: str | None,
) -> tuple[float, float, float, float, float | None]:
    """Return (tx, ty, sx, sy, rotate_deg)."""
    if not transform_str:
        return (0.0, 0.0, 1.0, 1.0, None)
    tx, ty, sx, sy = 0.0, 0.0, 1.0, 1.0
    rot: float | None = None
    for m in re.finditer(r"(translate|scale|rotate)\(([^)]+)\)", transform_str):
        kind = m.group(1)
        nums = [float(x) for x in re.split(r"[\s,]+", m.group(2).strip()) if x]
        if kind == "translate" and nums:
            tx += nums[0]
            if len(nums) > 1:
                ty += nums[1]
        elif kind == "scale" and nums:
            sx *= nums[0]
            sy *= nums[1] if len(nums) > 1 else nums[0]
        elif kind == "rotate" and nums:
            rot = nums[0]
    return (tx, ty, sx, sy, rot)


def _path_bbox(d_attr: str) -> BBox | None:
    """Compute approximate bounding box for an SVG path `d` attribute."""
    if not d_attr:
        return None
    tokens = re.findall(r"[A-Za-z]|-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?", d_attr)
    xs: list[float] = []
    ys: list[float] = []
    cx, cy = 0.0, 0.0
    cmd = ""
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.isalpha():
            cmd = tok
            i += 1
            continue
        try:
            if cmd in ("M", "L", "T"):
                cx, cy = float(tokens[i]), float(tokens[i + 1])
                xs.append(cx)
                ys.append(cy)
                i += 2
            elif cmd in ("m", "l", "t"):
                cx += float(tokens[i])
                cy += float(tokens[i + 1])
                xs.append(cx)
                ys.append(cy)
                i += 2
            elif cmd == "H":
                cx = float(tokens[i])
                xs.append(cx)
                ys.append(cy)
                i += 1
            elif cmd == "h":
                cx += float(tokens[i])
                xs.append(cx)
                ys.append(cy)
                i += 1
            elif cmd == "V":
                cy = float(tokens[i])
                xs.append(cx)
                ys.append(cy)
                i += 1
            elif cmd == "v":
                cy += float(tokens[i])
                xs.append(cx)
                ys.append(cy)
                i += 1
            elif cmd == "C":
                for k in range(0, 6, 2):
                    px, py = float(tokens[i + k]), float(tokens[i + k + 1])
                    xs.append(px)
                    ys.append(py)
                cx, cy = float(tokens[i + 4]), float(tokens[i + 5])
                i += 6
            elif cmd == "c":
                for k in range(0, 6, 2):
                    xs.append(cx + float(tokens[i + k]))
                    ys.append(cy + float(tokens[i + k + 1]))
                cx += float(tokens[i + 4])
                cy += float(tokens[i + 5])
                i += 6
            elif cmd in ("Q", "S"):
                for k in range(0, 4, 2):
                    xs.append(float(tokens[i + k]))
                    ys.append(float(tokens[i + k + 1]))
                cx, cy = float(tokens[i + 2]), float(tokens[i + 3])
                i += 4
            elif cmd in ("q", "s"):
                for k in range(0, 4, 2):
                    xs.append(cx + float(tokens[i + k]))
                    ys.append(cy + float(tokens[i + k + 1]))
                cx += float(tokens[i + 2])
                cy += float(tokens[i + 3])
                i += 4
            elif cmd == "A":
                cx, cy = float(tokens[i + 5]), float(tokens[i + 6])
                xs.append(cx)
                ys.append(cy)
                i += 7
            elif cmd == "a":
                cx += float(tokens[i + 5])
                cy += float(tokens[i + 6])
                xs.append(cx)
                ys.append(cy)
                i += 7
            else:
                i += 1
        except (IndexError, ValueError):
            break
    if not xs or not ys:
        return None
    minx, maxx = min(xs), max(xs)
    miny, maxy = min(ys), max(ys)
    return BBox(minx, miny, max(1.0, maxx - minx), max(1.0, maxy - miny))


def _is_neutral_color(rgb: tuple[int, int, int] | None) -> bool:
    if rgb is None:
        return True
    r, g, b = rgb
    if max(r, g, b) > 240 and min(r, g, b) > 240:
        return True  # near white
    if max(r, g, b) < 35 and min(r, g, b) < 35:
        return True  # near black
    spread = max(r, g, b) - min(r, g, b)
    if spread <= 14 and 60 <= sum(rgb) / 3 <= 240:
        return True  # gray grid/axes
    return False


def _compute_signature(values: list[str]) -> str:
    payload = "|".join(values)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def load_svg(path: Path) -> FigureIR:
    """Parse an SVG file into a FigureIR using pure stdlib xml.etree.ElementTree."""
    ir = FigureIR(source_path=str(path), kind="svg")
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError as err:
        ir.parse_errors.append(f"Cannot read SVG: {err}")
        return ir

    ir.raw_svg_text = raw
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as err:
        ir.parse_errors.append(f"Malformed SVG XML: {err}")
        return ir

    if _strip_ns(root.tag).lower() != "svg":
        ir.parse_errors.append(f"Root XML tag is <{_strip_ns(root.tag)}>, expected <svg>.")
        return ir

    vb_str = root.attrib.get("viewBox") or root.attrib.get("viewbox")
    w_attr = _parse_length(root.attrib.get("width"), 0.0)
    h_attr = _parse_length(root.attrib.get("height"), 0.0)

    if vb_str:
        parts = [float(x) for x in re.split(r"[\s,]+", vb_str.strip()) if x]
        if len(parts) == 4 and parts[2] > 0 and parts[3] > 0:
            ir.viewbox = (parts[0], parts[1], parts[2], parts[3])
    if ir.viewbox is None:
        vw = w_attr if w_attr > 0 else 640.0
        vh = h_attr if h_attr > 0 else 420.0
        ir.viewbox = (0.0, 0.0, vw, vh)

    ir.width_px = w_attr if w_attr > 0 else ir.viewbox[2]
    ir.height_px = h_attr if h_attr > 0 else ir.viewbox[3]

    sig_items: list[str] = []
    seen_series_colors: dict[tuple[int, int, int], str] = {}
    y_tick_numbers: list[float] = []
    subplot_map: dict[str, dict[str, Any]] = {}
    legend_bboxes: list[BBox] = []

    def walk(
        elem: ET.Element,
        ctx: dict[str, Any],
    ) -> None:
        tag = _strip_ns(elem.tag).lower()
        style = _parse_style(elem.attrib.get("style"))

        def get_attr(name: str, default: str | None = None) -> str | None:
            return elem.attrib.get(name) or style.get(name) or default

        tx_local, ty_local, sx_local, sy_local, rot_local = _parse_transform(
            elem.attrib.get("transform")
        )
        tx = ctx["tx"] + tx_local * ctx["sx"]
        ty = ctx["ty"] + ty_local * ctx["sy"]
        sx = ctx["sx"] * sx_local
        sy = ctx["sy"] * sy_local

        fill_str = get_attr("fill")
        stroke_str = get_attr("stroke")
        fill_rgb = parse_color(fill_str) if fill_str is not None else ctx["fill"]
        if fill_str and fill_str.strip().lower() == "none":
            fill_rgb = None
        stroke_rgb = parse_color(stroke_str) if stroke_str is not None else ctx["stroke"]
        if stroke_str and stroke_str.strip().lower() == "none":
            stroke_rgb = None

        fsize_str = get_attr("font-size")
        fsize = _parse_font_size(fsize_str, ctx["font_size"]) if fsize_str else ctx["font_size"]

        elem_id = (elem.attrib.get("id") or "").lower()
        elem_cls = (elem.attrib.get("class") or "").lower()
        data_role = (elem.attrib.get("data-role") or "").lower()
        data_subplot = elem.attrib.get("data-subplot") or ctx.get("subplot", "")
        data_metric = elem.attrib.get("data-metric") or ctx.get("metric", "")
        data_ylim = elem.attrib.get("data-ylim")
        in_legend = ctx["in_legend"] or ("legend" in elem_id) or ("legend" in elem_cls) or (data_role == "legend")

        if data_subplot and data_subplot not in subplot_map:
            subplot_map[data_subplot] = {
                "name": data_subplot,
                "metric": data_metric,
                "ylabel": "",
                "ylim": None,
            }
        if data_ylim and data_subplot:
            nums = [float(x) for x in re.split(r"[\s,]+", data_ylim.strip()) if x]
            if len(nums) == 2:
                subplot_map[data_subplot]["ylim"] = (nums[0], nums[1])
                if data_metric:
                    subplot_map[data_subplot]["metric"] = data_metric

        if tag == "rect":
            x = tx + _parse_length(elem.attrib.get("x"), 0.0) * sx
            y = ty + _parse_length(elem.attrib.get("y"), 0.0) * sy
            w = _parse_length(elem.attrib.get("width"), 0.0) * sx
            h = _parse_length(elem.attrib.get("height"), 0.0) * sy
            bbox = BBox(x, y, w, h)

            vb_w, vb_h = ir.viewbox[2], ir.viewbox[3]
            is_canvas_bg = (
                (elem_id in ("canvas-bg", "background", "bg") or (w >= vb_w * 0.8 and h >= vb_h * 0.8))
                and (fill_rgb is not None and sum(fill_rgb) > 650)
            )
            if is_canvas_bg and fill_rgb is not None:
                ir.bg_color = fill_rgb
            elif in_legend or data_role == "legend-box":
                legend_bboxes.append(bbox)
                ir.graphics.append(
                    GraphicElement(
                        kind="rect",
                        role="legend",
                        bbox=bbox,
                        fill=fill_rgb,
                        stroke=stroke_rgb,
                        label=elem.attrib.get("id", "legend"),
                    )
                )
            elif w > 0 and h > 0:
                is_bar = (
                    data_role == "bar"
                    or "bar" in elem_cls
                    or "bar" in elem_id
                    or (
                        fill_rgb is not None
                        and not _is_neutral_color(fill_rgb)
                        and "bg" not in elem_id
                        and "panel" not in elem_id
                        and "frame" not in elem_id
                        and "axes" not in elem_id
                        and not (w > vb_w * 0.65 and h > vb_h * 0.65)
                    )
                )
                role = "bar" if is_bar else "shape"
                data_val = elem.attrib.get("data-value")
                fval = float(data_val) if data_val else round(h, 3)
                if is_bar:
                    ir.has_bar_chart = True
                    ir.bar_values.append(fval)
                    sig_items.append(f"bar:{round(x, 2)}:{round(y, 2)}:{round(h, 2)}:{fval}")
                if elem.attrib.get("data-baseline") == "nonzero":
                    ir.bar_baseline_nonzero = True
                if elem.attrib.get("data-ylim-min"):
                    try:
                        ym = float(elem.attrib["data-ylim-min"])
                        ir.bar_ylim_min = ym
                        if ym > 0:
                            ir.bar_baseline_nonzero = True
                    except ValueError:
                        pass
                if fill_rgb and not _is_neutral_color(fill_rgb):
                    s_name = elem.attrib.get("data-series") or elem.attrib.get("id") or f"series-{len(seen_series_colors)+1}"
                    if fill_rgb not in seen_series_colors:
                        seen_series_colors[fill_rgb] = s_name
                ir.graphics.append(
                    GraphicElement(
                        kind="rect",
                        role=role,
                        bbox=bbox,
                        fill=fill_rgb,
                        stroke=stroke_rgb,
                        label=elem.attrib.get("data-series", ""),
                        data_value=fval if is_bar else None,
                    )
                )

        elif tag in ("polyline", "polygon"):
            pts_raw = elem.attrib.get("points", "")
            coords = [float(v) for v in re.split(r"[\s,]+", pts_raw.strip()) if v]
            pts = [(tx + coords[i] * sx, ty + coords[i + 1] * sy) for i in range(0, len(coords) - 1, 2)]
            if pts:
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                bbox = BBox(min(xs), min(ys), max(2.0, max(xs) - min(xs)), max(2.0, max(ys) - min(ys)))
                col = stroke_rgb or fill_rgb
                if col and not _is_neutral_color(col) and col not in seen_series_colors:
                    seen_series_colors[col] = elem.attrib.get("data-series") or elem.attrib.get("id") or f"series-{len(seen_series_colors)+1}"
                sig_items.append(
                    "poly:" + ",".join(f"{round(px, 1)}:{round(py, 1)}" for px, py in pts[:12])
                )
                ir.graphics.append(
                    GraphicElement(
                        kind=tag,
                        role="series",
                        bbox=bbox,
                        fill=fill_rgb,
                        stroke=stroke_rgb,
                        points=pts,
                        label=elem.attrib.get("data-series", ""),
                    )
                )

        elif tag == "path":
            d_attr = elem.attrib.get("d", "")
            bbox = _path_bbox(d_attr)
            if bbox:
                bbox = BBox(tx + bbox.x * sx, ty + bbox.y * sy, bbox.w * sx, bbox.h * sy)
                col = stroke_rgb or fill_rgb
                if col and not _is_neutral_color(col) and not in_legend and col not in seen_series_colors:
                    seen_series_colors[col] = elem.attrib.get("data-series") or elem.attrib.get("id") or f"series-{len(seen_series_colors)+1}"
                role = "legend" if in_legend else ("series" if col and not _is_neutral_color(col) else "shape")
                ir.graphics.append(
                    GraphicElement(
                        kind="path",
                        role=role,
                        bbox=bbox,
                        fill=fill_rgb,
                        stroke=stroke_rgb,
                    )
                )

        elif tag == "circle":
            cx_c = tx + _parse_length(elem.attrib.get("cx"), 0.0) * sx
            cy_c = ty + _parse_length(elem.attrib.get("cy"), 0.0) * sy
            r_c = _parse_length(elem.attrib.get("r"), 3.0) * max(sx, sy)
            bbox = BBox(cx_c - r_c, cy_c - r_c, r_c * 2, r_c * 2)
            col = fill_rgb or stroke_rgb
            if col and not _is_neutral_color(col) and not in_legend and col not in seen_series_colors:
                seen_series_colors[col] = elem.attrib.get("data-series") or f"series-{len(seen_series_colors)+1}"
            ir.graphics.append(
                GraphicElement(
                    kind="circle",
                    role="legend" if in_legend else "marker",
                    bbox=bbox,
                    fill=fill_rgb,
                    stroke=stroke_rgb,
                )
            )

        elif tag == "text":
            txt = "".join(elem.itertext()).strip()
            if txt:
                x = tx + _parse_length(elem.attrib.get("x"), 0.0) * sx
                y = ty + _parse_length(elem.attrib.get("y"), 0.0) * sy
                anchor = (get_attr("text-anchor", "start") or "start").lower()
                text_w = max(6.0, len(txt) * fsize * 0.56)
                text_h = max(6.0, fsize * 1.15)
                if rot_local is not None and abs(abs(rot_local) - 90.0) < 20.0:
                    # Rotated vertical axis label
                    bx = x - text_h * 0.8
                    by = y - text_w * (0.5 if anchor == "middle" else 1.0)
                    bbox = BBox(bx, by, text_h, text_w)
                    rotated = True
                else:
                    if anchor == "middle":
                        bx = x - text_w / 2.0
                    elif anchor == "end":
                        bx = x - text_w
                    else:
                        bx = x
                    by = y - text_h * 0.82
                    bbox = BBox(bx, by, text_w, text_h)
                    rotated = False

                role = data_role or ("legend" if in_legend else "label")
                if not data_role:
                    if "ylabel" in elem_id or "ylabel" in elem_cls:
                        role = "ylabel"
                    elif "xlabel" in elem_id or "xlabel" in elem_cls:
                        role = "xlabel"
                    elif "title" in elem_id or "title" in elem_cls:
                        role = "title"
                    elif "ytick" in elem_id or "ytick" in elem_cls:
                        role = "ytick"
                    elif "xtick" in elem_id or "xtick" in elem_cls:
                        role = "xtick"
                    elif rotated and x < ir.viewbox[0] + ir.viewbox[2] * 0.18:
                        role = "ylabel"
                    elif y > ir.viewbox[1] + ir.viewbox[3] * 0.86 and len(txt) > 3:
                        role = "xlabel"

                if role == "xlabel":
                    ir.has_xlabel = True
                    ir.xlabel_text = txt
                elif role == "ylabel":
                    ir.has_ylabel = True
                    ir.ylabel_text = txt
                    if data_subplot and data_subplot in subplot_map:
                        subplot_map[data_subplot]["ylabel"] = txt
                elif role == "ytick":
                    m_num = re.match(r"^(-?[0-9]+(?:\.[0-9]+)?)", txt.replace(",", ""))
                    if m_num:
                        y_tick_numbers.append(float(m_num.group(1)))

                if in_legend:
                    legend_bboxes.append(bbox)

                tcol = fill_rgb if fill_rgb is not None else (15, 23, 42)
                ir.texts.append(
                    TextElement(
                        text=txt,
                        font_size_raw=fsize,
                        x=x,
                        y=y,
                        bbox=bbox,
                        color=tcol,
                        bg_color=ir.bg_color,
                        role=role,
                        rotated=rotated,
                    )
                )
                sig_items.append(f"txt:{role}:{txt}")

        next_ctx = {
            "tx": tx,
            "ty": ty,
            "sx": sx,
            "sy": sy,
            "fill": fill_rgb,
            "stroke": stroke_rgb,
            "font_size": fsize,
            "in_legend": in_legend,
            "subplot": data_subplot,
            "metric": data_metric,
        }
        for child in elem:
            walk(child, next_ctx)

    walk(
        root,
        {
            "tx": 0.0,
            "ty": 0.0,
            "sx": 1.0,
            "sy": 1.0,
            "fill": (15, 23, 42),
            "stroke": None,
            "font_size": 12.0,
            "in_legend": False,
            "subplot": "",
            "metric": "",
        },
    )

    if legend_bboxes:
        lx1 = min(b.x for b in legend_bboxes)
        ly1 = min(b.y for b in legend_bboxes)
        lx2 = max(b.x2 for b in legend_bboxes)
        ly2 = max(b.y2 for b in legend_bboxes)
        ir.legend_bbox = BBox(lx1, ly1, lx2 - lx1, ly2 - ly1)

    if ir.has_bar_chart and y_tick_numbers and ir.bar_ylim_min is None:
        min_tick = min(y_tick_numbers)
        ir.bar_ylim_min = min_tick
        if min_tick > 0:
            ir.bar_baseline_nonzero = True

    if ir.has_xlabel is None:
        ir.has_xlabel = False
    if ir.has_ylabel is None:
        ir.has_ylabel = False

    ir.series_colors = [(name, rgb) for rgb, name in seen_series_colors.items()]
    for info in subplot_map.values():
        ir.subplots.append(
            SubplotInfo(
                name=info["name"],
                ylabel=info["ylabel"],
                ylim=info["ylim"],
                metric_hint=info["metric"] or info["ylabel"],
            )
        )
    ir.data_signature = _compute_signature(sig_items)
    return ir


# ---------------------------------------------------------------------------
# Pure-stdlib PNG decoder + optional Pillow upgrade
# ---------------------------------------------------------------------------

def _paeth_predictor(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _decode_png_stdlib(raw: bytes) -> tuple[int, int, float | None, list[list[tuple[int, int, int]]]]:
    """Decode PNG IHDR, pHYs, and 8-bit pixel grid using Python stdlib only."""
    if len(raw) < 24 or raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Invalid PNG file header.")

    pos = 8
    width = height = bit_depth = color_type = 0
    embedded_dpi: float | None = None
    idat_chunks: list[bytes] = []
    palette: list[tuple[int, int, int]] = []

    while pos + 8 <= len(raw):
        length = struct.unpack(">I", raw[pos : pos + 4])[0]
        ctype = raw[pos + 4 : pos + 8]
        data_start = pos + 8
        data_end = data_start + length
        if data_end + 4 > len(raw):
            raise ValueError("Truncated PNG chunk.")
        cdata = raw[data_start:data_end]
        pos = data_end + 4

        if ctype == b"IHDR" and len(cdata) >= 13:
            width, height, bit_depth, color_type, comp, filt, interlace = struct.unpack(
                ">IIBBBBB", cdata[:13]
            )
            if width <= 0 or height <= 0:
                raise ValueError("PNG has zero dimensions.")
            if interlace != 0:
                raise ValueError("Interlaced PNG unsupported in stdlib fallback.")
        elif ctype == b"pHYs" and len(cdata) == 9:
            ppu_x, ppu_y, unit = struct.unpack(">IIB", cdata)
            if unit == 1 and ppu_x > 0:
                embedded_dpi = round(ppu_x * 0.0254, 1)
        elif ctype == b"PLTE":
            for i in range(0, len(cdata) - 2, 3):
                palette.append((cdata[i], cdata[i + 1], cdata[i + 2]))
        elif ctype == b"IDAT":
            idat_chunks.append(cdata)
        elif ctype == b"IEND":
            break

    if width == 0 or height == 0:
        raise ValueError("PNG missing IHDR chunk.")

    # Pixel decode (best-effort for 8-bit non-interlaced PNGs; large images downsampled cleanly)
    pixels: list[list[tuple[int, int, int]]] = []
    channels_map = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
    bpp = channels_map.get(color_type, 0)
    if idat_chunks and bit_depth == 8 and bpp > 0:
        try:
            decompressed = zlib.decompress(b"".join(idat_chunks))
            stride = width * bpp
            expected_len = height * (stride + 1)
            if len(decompressed) >= expected_len:
                prev_row = bytearray(stride)
                step_y = max(1, height // 120)
                step_x = max(1, width // 160)
                offset = 0
                for y in range(height):
                    ftype = decompressed[offset]
                    offset += 1
                    row = bytearray(decompressed[offset : offset + stride])
                    offset += stride
                    if ftype == 1:
                        for i in range(bpp, stride):
                            row[i] = (row[i] + row[i - bpp]) & 0xFF
                    elif ftype == 2:
                        for i in range(stride):
                            row[i] = (row[i] + prev_row[i]) & 0xFF
                    elif ftype == 3:
                        for i in range(stride):
                            left = row[i - bpp] if i >= bpp else 0
                            row[i] = (row[i] + ((left + prev_row[i]) >> 1)) & 0xFF
                    elif ftype == 4:
                        for i in range(stride):
                            left = row[i - bpp] if i >= bpp else 0
                            up = prev_row[i]
                            up_left = prev_row[i - bpp] if i >= bpp else 0
                            row[i] = (row[i] + _paeth_predictor(left, up, up_left)) & 0xFF
                    prev_row = row

                    if y % step_y == 0 or y < 2 or y >= height - 2:
                        sampled_row: list[tuple[int, int, int]] = []
                        for x in range(width):
                            if x % step_x == 0 or x < 2 or x >= width - 2:
                                idx = x * bpp
                                if color_type == 0:
                                    v = row[idx]
                                    sampled_row.append((v, v, v))
                                elif color_type == 2:
                                    sampled_row.append((row[idx], row[idx + 1], row[idx + 2]))
                                elif color_type == 3:
                                    pi = row[idx]
                                    sampled_row.append(palette[pi] if pi < len(palette) else (255, 255, 255))
                                elif color_type == 4:
                                    v, a = row[idx], row[idx + 1] / 255.0
                                    out_v = round(v * a + 255 * (1 - a))
                                    sampled_row.append((out_v, out_v, out_v))
                                elif color_type == 6:
                                    r, g, b, a = row[idx], row[idx + 1], row[idx + 2], row[idx + 3] / 255.0
                                    sampled_row.append(
                                        (
                                            round(r * a + 255 * (1 - a)),
                                            round(g * a + 255 * (1 - a)),
                                            round(b * a + 255 * (1 - a)),
                                        )
                                    )
                        pixels.append(sampled_row)
        except zlib.error:
            pass

    return width, height, embedded_dpi, pixels


def _analyze_pixel_grid(
    grid: list[list[tuple[int, int, int]]], ir: FigureIR
) -> None:
    if not grid or not grid[0]:
        return
    gh = len(grid)
    gw = len(grid[0])

    # Estimate background from corners
    corners = [grid[0][0], grid[0][-1], grid[-1][0], grid[-1][-1]]
    bg = tuple(round(sum(c[i] for c in corners) / 4) for i in range(3))
    ir.bg_color = bg  # type: ignore[assignment]

    def dist(c1: tuple[int, int, int], c2: tuple[int, int, int]) -> float:
        return math.sqrt(sum((c1[i] - c2[i]) ** 2 for i in range(3)))

    # Border bleed check (top/bottom/left/right rows)
    bleed_edges: list[str] = []
    if sum(1 for p in grid[0] if dist(p, bg) > 30) > max(2, gw * 0.08):
        bleed_edges.append("top")
    if sum(1 for p in grid[-1] if dist(p, bg) > 30) > max(2, gw * 0.08):
        bleed_edges.append("bottom")
    if sum(1 for row in grid if dist(row[0], bg) > 30) > max(2, gh * 0.08):
        bleed_edges.append("left")
    if sum(1 for row in grid if dist(row[-1], bg) > 30) > max(2, gh * 0.08):
        bleed_edges.append("right")
    ir.raster_border_bleed_edges = bleed_edges

    # Quantize colorful foreground clusters
    buckets: dict[tuple[int, int, int], int] = {}
    for row in grid:
        for rgb in row:
            if dist(rgb, bg) < 28 or _is_neutral_color(rgb):
                continue
            q = (rgb[0] // 24 * 24 + 12, rgb[1] // 24 * 24 + 12, rgb[2] // 24 * 24 + 12)
            buckets[q] = buckets.get(q, 0) + 1

    clusters: list[tuple[int, int, int]] = []
    for col, _cnt in sorted(buckets.items(), key=lambda kv: kv[1], reverse=True):
        if all(dist(col, prev) > 45 for prev in clusters):
            clusters.append(col)
        if len(clusters) >= 6:
            break

    ir.series_colors = [(f"cluster-{i+1}", c) for i, c in enumerate(clusters)]


def load_png(path: Path, *, allow_pillow: bool = True) -> FigureIR:
    """Parse a PNG figure using Pillow when available, or pure-stdlib PNG decoder."""
    ir = FigureIR(source_path=str(path), kind="png")
    try:
        raw = path.read_bytes()
    except OSError as err:
        ir.parse_errors.append(f"Cannot read PNG: {err}")
        return ir

    ir.raw_data_uri = "data:image/png;base64," + base64.b64encode(raw).decode("ascii")
    ir.data_signature = hashlib.sha256(raw).hexdigest()[:16]

    if allow_pillow and HAS_PILLOW and _PILImage is not None:
        try:
            with _PILImage.open(path) as im:
                ir.width_px, ir.height_px = float(im.width), float(im.height)
                dpi_info = im.info.get("dpi")
                if isinstance(dpi_info, tuple) and dpi_info:
                    ir.embedded_dpi = round(float(dpi_info[0]), 1)
                rgb_im = im.convert("RGB")
                small = rgb_im.resize((min(160, im.width), min(120, im.height)))
                sw, sh = small.size
                px = list(small.getdata())
                grid = [px[y * sw : (y + 1) * sw] for y in range(sh)]
                _analyze_pixel_grid(grid, ir)
                ir.metadata["decoder"] = "pillow"
                return ir
        except Exception as err:
            ir.parse_errors.append(f"Pillow PNG decode failed: {err}")
            return ir

    try:
        w, h, emb_dpi, grid = _decode_png_stdlib(raw)
        ir.width_px = float(w)
        ir.height_px = float(h)
        ir.embedded_dpi = emb_dpi
        _analyze_pixel_grid(grid, ir)
        ir.metadata["decoder"] = "stdlib"
    except Exception as err:
        ir.parse_errors.append(f"PNG parse error: {err}")
    return ir


# ---------------------------------------------------------------------------
# Matplotlib Python AST loader (+ optional live Agg execution)
# ---------------------------------------------------------------------------

def _literal_number(node: ast.AST) -> float | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner = _literal_number(node.operand)
        return -inner if inner is not None else None
    return None


def _literal_pair(node: ast.AST) -> tuple[float, float] | None:
    if isinstance(node, (ast.Tuple, ast.List)) and len(node.elts) == 2:
        a = _literal_number(node.elts[0])
        b = _literal_number(node.elts[1])
        if a is not None and b is not None:
            return (a, b)
    return None


def _extract_numbers_from_ast(node: ast.AST) -> list[float]:
    nums: list[float] = []
    if isinstance(node, (ast.List, ast.Tuple)):
        for elt in node.elts:
            v = _literal_number(elt)
            if v is not None:
                nums.append(v)
    return nums


def _attr_name(node: ast.AST) -> tuple[str, str]:
    if isinstance(node, ast.Attribute):
        owner = node.value.id if isinstance(node.value, ast.Name) else ast.unparse(node.value)
        return owner, node.attr
    if isinstance(node, ast.Name):
        return "", node.id
    return "", ""


def load_python_plot(path: Path, *, execute: bool = False) -> FigureIR:
    """Static AST inspection of a Matplotlib Python plotting script (+ optional Agg exec)."""
    ir = FigureIR(source_path=str(path), kind="python")
    try:
        src = path.read_text(encoding="utf-8", errors="replace")
    except OSError as err:
        ir.parse_errors.append(f"Cannot read Python file: {err}")
        return ir

    try:
        tree = ast.parse(src, filename=str(path))
    except SyntaxError as err:
        ir.parse_errors.append(f"Python syntax error at line {err.lineno}: {err.msg}")
        return ir

    ir.has_xlabel = False
    ir.has_ylabel = False
    sig_items: list[str] = []
    seen_colors: dict[tuple[int, int, int], str] = {}
    subplots_by_owner: dict[str, SubplotInfo] = {}

    def ensure_subplot(owner: str, line: int) -> SubplotInfo:
        key = owner or "main"
        if key not in subplots_by_owner:
            subplots_by_owner[key] = SubplotInfo(name=key, line_no=line)
        return subplots_by_owner[key]

    for node in ast.walk(tree):
        # Inspect rcParams subscripts: plt.rcParams["font.size"] = 6
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            tgt = node.targets[0]
            if isinstance(tgt, ast.Subscript) and isinstance(tgt.slice, ast.Constant):
                key_name = str(tgt.slice.value)
                if key_name == "figure.figsize":
                    pair = _literal_pair(node.value)
                    if pair:
                        ir.script_figsize_in = pair
                elif key_name in ("font.size", "axes.labelsize", "xtick.labelsize", "ytick.labelsize", "legend.fontsize"):
                    v = _literal_number(node.value)
                    if v is not None:
                        ir.script_fontsizes.append((node.lineno, v, f"rcParams[{key_name}]"))
                elif key_name in ("figure.dpi", "savefig.dpi"):
                    v = _literal_number(node.value)
                    if v is not None:
                        ir.script_dpi = v
                elif key_name == "image.cmap" and isinstance(node.value, ast.Constant):
                    ir.colormaps.append(str(node.value.value))

        if not isinstance(node, ast.Call):
            continue

        owner, func = _attr_name(node.func)
        kw = {k.arg: k.value for k in node.keywords if k.arg}

        if func in ("figure", "subplots"):
            if "figsize" in kw:
                pair = _literal_pair(kw["figsize"])
                if pair:
                    ir.script_figsize_in = pair
            if "dpi" in kw:
                v = _literal_number(kw["dpi"])
                if v is not None:
                    ir.script_dpi = v

        if func == "savefig":
            if "dpi" in kw:
                v = _literal_number(kw["dpi"])
                if v is not None:
                    ir.script_dpi = v

        if "fontsize" in kw:
            v = _literal_number(kw["fontsize"])
            if v is not None:
                ir.script_fontsizes.append((node.lineno, v, f"{func}(fontsize=...)"))
        if "labelsize" in kw:
            v = _literal_number(kw["labelsize"])
            if v is not None:
                ir.script_fontsizes.append((node.lineno, v, f"{func}(labelsize=...)"))

        if "cmap" in kw and isinstance(kw["cmap"], ast.Constant) and isinstance(kw["cmap"].value, str):
            ir.colormaps.append(kw["cmap"].value)

        for ckey in ("color", "c", "colors"):
            if ckey in kw:
                cnode = kw[ckey]
                if isinstance(cnode, ast.Constant) and isinstance(cnode.value, str):
                    rgb = parse_color(cnode.value)
                    if rgb and not _is_neutral_color(rgb):
                        seen_colors.setdefault(rgb, cnode.value)
                elif isinstance(cnode, (ast.List, ast.Tuple)):
                    for elt in cnode.elts:
                        if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                            rgb = parse_color(elt.value)
                            if rgb and not _is_neutral_color(rgb):
                                seen_colors.setdefault(rgb, elt.value)

        if func in ("xlabel", "set_xlabel"):
            ir.has_xlabel = True
            if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                ir.xlabel_text = node.args[0].value
                ir.texts.append(
                    TextElement(
                        text=ir.xlabel_text,
                        font_size_raw=ir.script_fontsizes[-1][1] if ir.script_fontsizes else 10.0,
                        x=0.0,
                        y=0.0,
                        bbox=BBox(0, 0, 10, 10),
                        role="xlabel",
                        line_no=node.lineno,
                    )
                )

        if func in ("ylabel", "set_ylabel"):
            ir.has_ylabel = True
            if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                txt = node.args[0].value
                ir.ylabel_text = txt
                sp = ensure_subplot(owner, node.lineno)
                sp.ylabel = txt
                sp.metric_hint = txt
                ir.texts.append(
                    TextElement(
                        text=txt,
                        font_size_raw=ir.script_fontsizes[-1][1] if ir.script_fontsizes else 10.0,
                        x=0.0,
                        y=0.0,
                        bbox=BBox(0, 0, 10, 10),
                        role="ylabel",
                        line_no=node.lineno,
                    )
                )

        if func in ("bar", "barh"):
            ir.has_bar_chart = True
            for arg in node.args[:2]:
                vals = _extract_numbers_from_ast(arg)
                if vals:
                    ir.bar_values.extend(vals)
                    sig_items.append("bar:" + ",".join(str(v) for v in vals))

        if func == "plot":
            for arg in node.args[:2]:
                vals = _extract_numbers_from_ast(arg)
                if vals:
                    sig_items.append("plot:" + ",".join(str(v) for v in vals))

        if func in ("ylim", "set_ylim"):
            pair: tuple[float, float] | None = None
            if len(node.args) == 1:
                pair = _literal_pair(node.args[0])
            elif len(node.args) >= 2:
                a = _literal_number(node.args[0])
                b = _literal_number(node.args[1])
                if a is not None and b is not None:
                    pair = (a, b)
            elif "bottom" in kw and "top" in kw:
                a = _literal_number(kw["bottom"])
                b = _literal_number(kw["top"])
                if a is not None and b is not None:
                    pair = (a, b)
            if pair:
                sp = ensure_subplot(owner, node.lineno)
                sp.ylim = pair
                ir.bar_ylim_min = pair[0] if ir.bar_ylim_min is None else min(ir.bar_ylim_min, pair[0])

        if func == "legend":
            loc_val = ""
            if "loc" in kw and isinstance(kw["loc"], ast.Constant):
                loc_val = str(kw["loc"].value)
            if loc_val in ("center", "best") and ir.has_bar_chart:
                ir.metadata["legend_loc"] = loc_val

    if ir.has_bar_chart and ir.bar_ylim_min is not None and ir.bar_ylim_min > 0:
        ir.bar_baseline_nonzero = True

    ir.series_colors = [(name, rgb) for rgb, name in seen_colors.items()]
    ir.subplots = list(subplots_by_owner.values())
    ir.data_signature = _compute_signature(sig_items)

    # Convert script fontsize points into TextElements if none captured yet
    if not ir.texts and ir.script_fontsizes:
        for ln, fsz, ctx_label in ir.script_fontsizes:
            ir.texts.append(
                TextElement(
                    text=ctx_label,
                    font_size_raw=fsz,
                    x=0.0,
                    y=0.0,
                    bbox=BBox(0, 0, 10, 10),
                    role="script-font",
                    line_no=ln,
                )
            )

    if execute:
        if not HAS_MATPLOTLIB:
            ir.metadata["execute_status"] = "matplotlib_not_installed"
        else:
            ir.metadata["execute_status"] = _execute_matplotlib_script(path, ir)

    return ir


def _execute_matplotlib_script(path: Path, ir: FigureIR) -> str:
    """Safely execute a Matplotlib script with Agg backend in a temp directory."""
    with tempfile.TemporaryDirectory(prefix="figcop-exec-") as tmp:
        env = dict(os.environ)
        env["MPLBACKEND"] = "Agg"
        proc = subprocess.run(
            [sys.executable, str(path.resolve())],
            cwd=tmp,
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if proc.returncode != 0:
            return f"failed (exit {proc.returncode}): {(proc.stderr or proc.stdout).strip()[:200]}"
        rendered = list(Path(tmp).glob("*.svg")) + list(Path(tmp).glob("*.png"))
        if rendered:
            ir.metadata["executed_outputs"] = [p.name for p in rendered]
        return f"ok ({len(rendered)} artifact(s) rendered)"


def load_figure(
    target_path: Path,
    *,
    execute: bool = False,
    allow_pillow: bool = True,
) -> FigureIR:
    """Dispatch loader by file extension."""
    if not target_path.exists():
        ir = FigureIR(source_path=str(target_path), kind="unknown")
        ir.parse_errors.append(f"Target file not found: {target_path}")
        return ir
    if target_path.is_dir():
        ir = FigureIR(source_path=str(target_path), kind="unknown")
        ir.parse_errors.append(f"Target is a directory, expected an SVG, PNG, or .py plot script: {target_path}")
        return ir

    ext = target_path.suffix.lower()
    if ext == ".svg":
        return load_svg(target_path)
    if ext == ".png":
        return load_png(target_path, allow_pillow=allow_pillow)
    if ext == ".py":
        return load_python_plot(target_path, execute=execute)

    ir = FigureIR(source_path=str(target_path), kind="unknown")
    ir.parse_errors.append(f"Unsupported figure format '{ext}'. Supported: .svg, .png, .py")
    return ir
