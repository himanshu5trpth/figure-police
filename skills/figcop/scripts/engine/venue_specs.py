"""Venue column widths, print font thresholds, and DPI specifications."""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class VenueSpec:
    """Publication venue layout constraints."""

    venue_id: str
    name: str
    width_mm: float
    min_font_pt: float
    fail_font_pt: float
    min_dpi: int
    notes: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


VENUES: dict[str, VenueSpec] = {
    "ieee-single": VenueSpec(
        venue_id="ieee-single",
        name="IEEE Two-Column (Single Column)",
        width_mm=85.0,
        min_font_pt=7.0,
        fail_font_pt=6.0,
        min_dpi=300,
        notes="Standard IEEE 2-column single figure slot (85 mm / 3.35 in).",
    ),
    "ieee-double": VenueSpec(
        venue_id="ieee-double",
        name="IEEE Two-Column (Full Width)",
        width_mm=178.0,
        min_font_pt=7.0,
        fail_font_pt=6.0,
        min_dpi=300,
        notes="IEEE full-page spanning figure* width (178 mm / 7.0 in).",
    ),
    "neurips": VenueSpec(
        venue_id="neurips",
        name="NeurIPS (Single Column Textwidth)",
        width_mm=139.7,
        min_font_pt=7.0,
        fail_font_pt=6.0,
        min_dpi=300,
        notes="NeurIPS single-column 5.5 in (139.7 mm) textwidth.",
    ),
    "icml": VenueSpec(
        venue_id="icml",
        name="ICML (Single Column)",
        width_mm=82.55,
        min_font_pt=7.0,
        fail_font_pt=6.0,
        min_dpi=300,
        notes="ICML two-column single slot 3.25 in (82.55 mm); full width is 171.45 mm.",
    ),
    "iclr": VenueSpec(
        venue_id="iclr",
        name="ICLR (Single Column Textwidth)",
        width_mm=139.7,
        min_font_pt=7.0,
        fail_font_pt=6.0,
        min_dpi=300,
        notes="ICLR single-column 5.5 in (139.7 mm) textwidth.",
    ),
    "nature-single": VenueSpec(
        venue_id="nature-single",
        name="Nature (Single Column)",
        width_mm=89.0,
        min_font_pt=7.0,
        fail_font_pt=6.0,
        min_dpi=300,
        notes="Nature single-column width (89 mm); double-column is 183 mm.",
    ),
    "acm-sigconf": VenueSpec(
        venue_id="acm-sigconf",
        name="ACM SIGCONF (Single Column)",
        width_mm=84.7,
        min_font_pt=7.0,
        fail_font_pt=6.0,
        min_dpi=300,
        notes="ACM SIGCONF two-column single slot (3.33 in / 84.7 mm).",
    ),
    "a4-print": VenueSpec(
        venue_id="a4-print",
        name="A4 Technical Report / Thesis",
        width_mm=160.0,
        min_font_pt=7.0,
        fail_font_pt=6.0,
        min_dpi=300,
        notes="A4 page width (210 mm) minus standard 25 mm left/right margins.",
    ),
}


def resolve_venue(
    venue_id: str | None = None,
    width_mm: float | None = None,
    dpi: int | None = None,
) -> VenueSpec:
    """Resolve venue spec with optional explicit width/DPI overrides."""
    key = (venue_id or "ieee-single").strip().lower()
    if key not in VENUES:
        valid = ", ".join(sorted(VENUES))
        raise ValueError(f"Unknown venue '{venue_id}'. Choose one of: {valid}")
    base = VENUES[key]
    return VenueSpec(
        venue_id=base.venue_id,
        name=base.name,
        width_mm=float(width_mm) if width_mm is not None else base.width_mm,
        min_font_pt=base.min_font_pt,
        fail_font_pt=base.fail_font_pt,
        min_dpi=int(dpi) if dpi is not None else base.min_dpi,
        notes=base.notes,
    )


def list_venues() -> list[VenueSpec]:
    """Return all built-in venue specs in stable presentation order."""
    order = [
        "ieee-single",
        "ieee-double",
        "neurips",
        "icml",
        "iclr",
        "nature-single",
        "acm-sigconf",
        "a4-print",
    ]
    return [VENUES[k] for k in order]
