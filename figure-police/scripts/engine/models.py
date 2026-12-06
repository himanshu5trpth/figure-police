"""Core data models, constants, and status types for Figure Police (`figcop`)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

PROJECT_NAME = "Figure Police"
ALIAS = "figcop"
VERSION = "0.1.0"

STATUS_PASS = "PASS"
STATUS_FAIL = "FAIL"
STATUS_WARNING = "WARNING"
STATUS_NOT_RUN = "NOT_RUN"
STATUS_UNKNOWN = "UNKNOWN"

VALID_STATUSES = {
    STATUS_PASS,
    STATUS_FAIL,
    STATUS_WARNING,
    STATUS_NOT_RUN,
    STATUS_UNKNOWN,
}

SEVERITY_CRITICAL = "critical"
SEVERITY_HIGH = "high"
SEVERITY_MEDIUM = "medium"
SEVERITY_LOW = "low"
SEVERITY_INFO = "info"


@dataclass
class BBox:
    """Axis-aligned 2D bounding box in figure coordinate units."""

    x: float
    y: float
    w: float
    h: float

    @property
    def x2(self) -> float:
        return self.x + max(0.0, self.w)

    @property
    def y2(self) -> float:
        return self.y + max(0.0, self.h)

    @property
    def area(self) -> float:
        return max(0.0, self.w) * max(0.0, self.h)

    def intersects(self, other: BBox, pad: float = 0.0) -> bool:
        return not (
            self.x2 - pad <= other.x
            or other.x2 - pad <= self.x
            or self.y2 - pad <= other.y
            or other.y2 - pad <= self.y
        )

    def intersection_area(self, other: BBox) -> float:
        ix1 = max(self.x, other.x)
        iy1 = max(self.y, other.y)
        ix2 = min(self.x2, other.x2)
        iy2 = min(self.y2, other.y2)
        if ix2 <= ix1 or iy2 <= iy1:
            return 0.0
        return (ix2 - ix1) * (iy2 - iy1)

    def outside_bounds(
        self, vx: float, vy: float, vw: float, vh: float, tol: float = 0.5
    ) -> list[str]:
        edges: list[str] = []
        if self.x < vx - tol:
            edges.append("left")
        if self.y < vy - tol:
            edges.append("top")
        if self.x2 > vx + vw + tol:
            edges.append("right")
        if self.y2 > vy + vh + tol:
            edges.append("bottom")
        return edges

    def to_dict(self) -> dict[str, float]:
        return {
            "x": round(self.x, 2),
            "y": round(self.y, 2),
            "w": round(self.w, 2),
            "h": round(self.h, 2),
        }


@dataclass
class TextElement:
    """Text label extracted from an SVG figure or Matplotlib AST."""

    text: str
    font_size_raw: float
    x: float
    y: float
    bbox: BBox
    color: tuple[int, int, int] = (15, 23, 42)
    bg_color: tuple[int, int, int] = (255, 255, 255)
    role: str = "label"
    line_no: int = 0
    rotated: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "font_size_raw": round(self.font_size_raw, 2),
            "x": round(self.x, 2),
            "y": round(self.y, 2),
            "bbox": self.bbox.to_dict(),
            "color": list(self.color),
            "bg_color": list(self.bg_color),
            "role": self.role,
            "line_no": self.line_no,
            "rotated": self.rotated,
        }


@dataclass
class GraphicElement:
    """Graphical primitive (bar, line, marker, legend box, axis frame)."""

    kind: str
    role: str
    bbox: BBox
    fill: tuple[int, int, int] | None = None
    stroke: tuple[int, int, int] | None = None
    label: str = ""
    series_id: str = ""
    data_value: float | None = None
    points: list[tuple[float, float]] = field(default_factory=list)
    line_no: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "role": self.role,
            "bbox": self.bbox.to_dict(),
            "fill": list(self.fill) if self.fill else None,
            "stroke": list(self.stroke) if self.stroke else None,
            "label": self.label,
            "series_id": self.series_id,
            "data_value": self.data_value,
            "line_no": self.line_no,
        }


@dataclass
class SubplotInfo:
    """Metadata for a panel or subplot inside a figure."""

    name: str
    ylabel: str = ""
    ylim: tuple[float, float] | None = None
    metric_hint: str = ""
    line_no: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "ylabel": self.ylabel,
            "ylim": list(self.ylim) if self.ylim else None,
            "metric_hint": self.metric_hint,
            "line_no": self.line_no,
        }


@dataclass
class FigureIR:
    """Unified intermediate representation for SVG, PNG, and Matplotlib Python scripts."""

    source_path: str
    kind: str  # "svg" | "png" | "python" | "unknown"
    width_px: float | None = None
    height_px: float | None = None
    viewbox: tuple[float, float, float, float] | None = None
    embedded_dpi: float | None = None
    bg_color: tuple[int, int, int] = (255, 255, 255)
    texts: list[TextElement] = field(default_factory=list)
    graphics: list[GraphicElement] = field(default_factory=list)
    series_colors: list[tuple[str, tuple[int, int, int]]] = field(default_factory=list)
    colormaps: list[str] = field(default_factory=list)
    subplots: list[SubplotInfo] = field(default_factory=list)
    legend_bbox: BBox | None = None
    has_xlabel: bool | None = None
    has_ylabel: bool | None = None
    xlabel_text: str = ""
    ylabel_text: str = ""
    has_bar_chart: bool = False
    bar_baseline_nonzero: bool = False
    bar_ylim_min: float | None = None
    bar_values: list[float] = field(default_factory=list)
    script_figsize_in: tuple[float, float] | None = None
    script_dpi: float | None = None
    script_fontsizes: list[tuple[int, float, str]] = field(default_factory=list)
    raster_border_bleed_edges: list[str] = field(default_factory=list)
    data_signature: str = ""
    raw_svg_text: str = ""
    raw_data_uri: str = ""
    parse_errors: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_path": self.source_path,
            "kind": self.kind,
            "width_px": self.width_px,
            "height_px": self.height_px,
            "viewbox": list(self.viewbox) if self.viewbox else None,
            "embedded_dpi": self.embedded_dpi,
            "bg_color": list(self.bg_color),
            "text_count": len(self.texts),
            "graphic_count": len(self.graphics),
            "series_colors": [
                {"name": name, "rgb": list(rgb)} for name, rgb in self.series_colors
            ],
            "colormaps": self.colormaps,
            "subplots": [s.to_dict() for s in self.subplots],
            "legend_bbox": self.legend_bbox.to_dict() if self.legend_bbox else None,
            "has_xlabel": self.has_xlabel,
            "has_ylabel": self.has_ylabel,
            "xlabel_text": self.xlabel_text,
            "ylabel_text": self.ylabel_text,
            "has_bar_chart": self.has_bar_chart,
            "bar_baseline_nonzero": self.bar_baseline_nonzero,
            "bar_ylim_min": self.bar_ylim_min,
            "script_figsize_in": list(self.script_figsize_in) if self.script_figsize_in else None,
            "script_dpi": self.script_dpi,
            "raster_border_bleed_edges": self.raster_border_bleed_edges,
            "data_signature": self.data_signature,
            "parse_errors": self.parse_errors,
            "metadata": self.metadata,
        }


@dataclass
class RuleResult:
    """Outcome of a single deterministic rule check."""

    rule_id: str
    name: str
    status: str
    severity: str
    message: str
    location: str = ""
    evidence: str = ""
    fix: str = ""
    penalty: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AuditReport:
    """Complete audit report for one figure target."""

    target: str
    venue_id: str
    venue_name: str
    target_width_mm: float
    min_dpi: int
    min_font_pt: float
    fail_font_pt: float
    score: int
    verdict: str
    verdict_quip: str
    rules: list[RuleResult]
    figure_ir: FigureIR
    patch_suggestions: dict[str, Any] = field(default_factory=dict)
    preview_artifacts: dict[str, str] = field(default_factory=dict)
    timestamp: str = ""

    def to_dict(self) -> dict[str, Any]:
        counts = {
            STATUS_PASS: sum(1 for r in self.rules if r.status == STATUS_PASS),
            STATUS_FAIL: sum(1 for r in self.rules if r.status == STATUS_FAIL),
            STATUS_WARNING: sum(1 for r in self.rules if r.status == STATUS_WARNING),
            STATUS_NOT_RUN: sum(1 for r in self.rules if r.status == STATUS_NOT_RUN),
            STATUS_UNKNOWN: sum(1 for r in self.rules if r.status == STATUS_UNKNOWN),
        }
        return {
            "tool": PROJECT_NAME,
            "alias": ALIAS,
            "version": VERSION,
            "target": self.target,
            "venue": {
                "id": self.venue_id,
                "name": self.venue_name,
                "target_width_mm": self.target_width_mm,
                "min_dpi": self.min_dpi,
                "min_font_pt": self.min_font_pt,
                "fail_font_pt": self.fail_font_pt,
            },
            "score": self.score,
            "verdict": self.verdict,
            "verdict_quip": self.verdict_quip,
            "counts": counts,
            "rules": [r.to_dict() for r in self.rules],
            "figure": self.figure_ir.to_dict(),
            "patch_suggestions": self.patch_suggestions,
            "preview_artifacts": self.preview_artifacts,
            "timestamp": self.timestamp,
        }
