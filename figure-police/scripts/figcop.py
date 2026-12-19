#!/usr/bin/env python3
"""Figure Police (`figcop`) — CLI for print-readiness and visual-honesty auditing."""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from engine.contact_sheet import HAS_PILLOW, generate_contact_sheet
from engine.figure_loader import HAS_MATPLOTLIB, load_figure
from engine.models import ALIAS, AuditReport, PROJECT_NAME, VERSION
from engine.reporters import (
    render_batch,
    render_html_lightbox,
    render_json,
    render_markdown,
    render_terminal,
)
from engine.rules_engine import evaluate_rules
from engine.venue_specs import list_venues, resolve_venue
from engine.visual_fixer import generate_visual_patches

HOST_TARGETS = {
    "claude": Path(".claude") / "skills" / "figcop",
    "antigravity": Path(".agents") / "skills" / "figcop",
    "codex": Path(".codex") / "skills" / "figcop",
    "cursor": Path(".cursor") / "skills" / "figcop",
}


def _find_demo_figure() -> Path | None:
    candidates = [
        SCRIPT_DIR.parent.parent / "examples" / "crime-scene-plot" / "dense_ablation.svg",
        SCRIPT_DIR.parent / "examples" / "crime-scene-plot" / "dense_ablation.svg",
        SCRIPT_DIR.parent.parent.parent / "examples" / "crime-scene-plot" / "dense_ablation.svg",
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def _find_skill_source() -> Path:
    candidates = [
        Path.cwd() / "skills" / "figcop",
        SCRIPT_DIR.parent,
        SCRIPT_DIR.parent.parent / "skills" / "figcop",
    ]
    for parent in SCRIPT_DIR.parents:
        candidates.append(parent / "skills" / "figcop")
        candidates.append(parent / "skill")
    for cand in candidates:
        if (cand / "SKILL.md").is_file():
            return cand
    raise FileNotFoundError("Could not locate bundled SKILL.md directory.")


def _load_config(path_str: str | None) -> dict[str, Any]:
    if not path_str:
        return {}
    p = Path(path_str)
    if not p.is_file():
        raise FileNotFoundError(f"Config file not found: {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def _write_or_print(text: str, output_path: str | None, *, dry_run: bool = False) -> None:
    if output_path:
        if dry_run:
            print(f"[dry-run] Would write {len(text)} bytes to {output_path}")
            return
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"Wrote report to {out}")
    else:
        sys.stdout.write(text)


def _add_common_flags(p: argparse.ArgumentParser, *, is_subparser: bool = False) -> None:
    sup = argparse.SUPPRESS
    p.add_argument("--venue", default=sup if is_subparser else None, help="Target publication venue (default: ieee-single).")
    p.add_argument("--width-mm", type=float, default=sup if is_subparser else None, help="Override target print column width in millimeters.")
    p.add_argument("--dpi", type=int, default=sup if is_subparser else None, help="Override minimum required raster DPI (default: 300).")
    p.add_argument("--allow-nonzero-bar", action="store_true", default=sup if is_subparser else False, help="Suppress truncated non-zero bar-chart baseline warnings.")
    p.add_argument("--preview-dir", metavar="DIR", default=sup if is_subparser else None, help="Directory to write 4-panel contact sheet proofs.")
    p.add_argument("--fail-under", type=int, metavar="SCORE", default=sup if is_subparser else None, help="Exit with code 1 if Print Readiness Score is below SCORE.")
    p.add_argument("--execute", action="store_true", default=sup if is_subparser else False, help="Execute Python Matplotlib scripts with Agg backend when Matplotlib is installed.")
    p.add_argument("--config", metavar="FILE", default=sup if is_subparser else None, help="Load JSON configuration defaults.")
    p.add_argument("--output", "-o", metavar="FILE", default=sup if is_subparser else None, help="Write report output to FILE instead of stdout.")
    p.add_argument(
        "--format",
        "-f",
        choices=["terminal", "json", "markdown", "html"],
        default=sup if is_subparser else None,
        help="Output format (default: terminal).",
    )
    p.add_argument("--verbose", "-v", action="store_true", default=sup if is_subparser else False, help="Show detailed evidence, fixes, and data-integrity signatures.")
    p.add_argument("--quiet", "-q", action="store_true", default=sup if is_subparser else False, help="Print one-line score summary only.")
    p.add_argument("--dry-run", action="store_true", default=sup if is_subparser else False, help="Preview planned outputs without writing files.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=ALIAS,
        description=(
            f"{PROJECT_NAME} v{VERSION} — Merciless venue production editor with an 85 mm column ruler "
            "and grayscale printer. Audits SVG, PNG, and Matplotlib scripts before submission."
        ),
    )
    parser.add_argument("--version", action="version", version=f"{PROJECT_NAME} ({ALIAS}) {VERSION}")
    _add_common_flags(parser, is_subparser=False)

    sub_common = argparse.ArgumentParser(add_help=False)
    _add_common_flags(sub_common, is_subparser=True)

    sub = parser.add_subparsers(dest="command", required=True)

    p_audit = sub.add_parser("audit", parents=[sub_common], help="Audit a figure or directory of figures against venue print rules.")
    p_audit.add_argument("target", help="Path to SVG, PNG, Python Matplotlib script, or flat directory.")

    p_prev = sub.add_parser("preview", parents=[sub_common], help="Render a 4-panel print & CVD contact sheet proof.")
    p_prev.add_argument("target", help="Path to SVG, PNG, or Python Matplotlib script.")

    sub.add_parser("venues", parents=[sub_common], help="List built-in publication venue widths, font limits, and DPI rules.")

    p_patch = sub.add_parser("style-patch", parents=[sub_common], help="Emit non-destructive Matplotlib rcParams and SVG layout diff.")
    p_patch.add_argument("target", nargs="?", default=None, help="Optional figure file to tailor the patch against.")

    sub.add_parser("demo", parents=[sub_common], help="Inspect the bundled crime-scene plot (examples/crime-scene-plot/dense_ablation.svg).")

    p_host = sub.add_parser("install-host", parents=[sub_common], help="Install portable /figcop skill into a workspace host.")
    p_host.add_argument("host", choices=sorted(HOST_TARGETS), help="Target AI host (claude, antigravity, codex, cursor).")
    p_host.add_argument("--workspace", default=".", help="Workspace directory path (default: .).")

    sub.add_parser("doctor", parents=[sub_common], help="Check Python version, optional Pillow/Matplotlib adapters, and demo fixtures.")

    return parser


def _run_audit(
    target_path: Path,
    *,
    venue_id: str | None,
    width_mm: float | None,
    dpi: int | None,
    allow_nonzero_bar: bool,
    execute: bool,
    preview_dir: str | None,
    dry_run: bool,
) -> tuple[AuditReport, Any]:
    venue = resolve_venue(venue_id, width_mm, dpi)
    ir = load_figure(target_path, execute=execute)
    rules, score, verdict, quip = evaluate_rules(ir, venue, allow_nonzero_bar=allow_nonzero_bar)
    patches = generate_visual_patches(ir, venue, rules)
    pdir = Path(preview_dir) if preview_dir else None
    preview_art = generate_contact_sheet(ir, venue, rules, output_dir=pdir, dry_run=dry_run)
    report = AuditReport(
        target=str(target_path),
        venue_id=venue.venue_id,
        venue_name=venue.name,
        target_width_mm=venue.width_mm,
        min_dpi=venue.min_dpi,
        min_font_pt=venue.min_font_pt,
        fail_font_pt=venue.fail_font_pt,
        score=score,
        verdict=verdict,
        verdict_quip=quip,
        rules=rules,
        figure_ir=ir,
        patch_suggestions=patches,
        preview_artifacts=preview_art,
        timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    return report, venue


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        cfg = _load_config(args.config)
    except (FileNotFoundError, json.JSONDecodeError) as err:
        sys.stderr.write(f"Configuration error: {err}\n")
        return 2

    venue_id = args.venue or cfg.get("venue", "ieee-single")
    width_mm = args.width_mm if args.width_mm is not None else cfg.get("width_mm")
    dpi = args.dpi if args.dpi is not None else cfg.get("dpi")
    allow_nonzero_bar = bool(args.allow_nonzero_bar or cfg.get("allow_nonzero_bar", False))
    preview_dir = args.preview_dir or cfg.get("preview_dir")
    fail_under = args.fail_under if args.fail_under is not None else cfg.get("fail_under")
    fmt = (args.format or cfg.get("format") or "terminal").lower()
    output_path = args.output or cfg.get("output")
    verbose = bool(args.verbose or cfg.get("verbose", False))
    quiet = bool(args.quiet or cfg.get("quiet", False))
    dry_run = bool(args.dry_run)
    execute = bool(args.execute)

    cmd = args.command

    if cmd == "venues":
        venues = list_venues()
        if fmt == "json":
            _write_or_print(json.dumps([v.to_dict() for v in venues], indent=2) + "\n", output_path, dry_run=dry_run)
        elif fmt == "markdown":
            md = [
                "| Venue ID | Name | Width (mm) | Min Font (pt) | Min DPI |",
                "| --- | --- | ---: | ---: | ---: |",
            ]
            for v in venues:
                md.append(f"| `{v.venue_id}` | {v.name} | {v.width_mm:.2f} | {v.min_font_pt:.1f} | {v.min_dpi} |")
            _write_or_print("\n".join(md) + "\n", output_path, dry_run=dry_run)
        else:
            lines = [f"{PROJECT_NAME} — Built-in Venue Profiles", ""]
            for v in venues:
                lines.append(f"  {v.venue_id:<14} {v.width_mm:6.2f} mm | min {v.min_font_pt:.1f}pt | {v.min_dpi} DPI | {v.name}")
            _write_or_print("\n".join(lines) + "\n", output_path, dry_run=dry_run)
        return 0

    if cmd == "doctor":
        demo_fig = _find_demo_figure()
        info = {
            "tool": PROJECT_NAME,
            "alias": ALIAS,
            "version": VERSION,
            "python": platform.python_version(),
            "platform": platform.platform(),
            "zero_dependency_core": True,
            "optional_pillow": HAS_PILLOW,
            "optional_matplotlib": HAS_MATPLOTLIB,
            "demo_fixture": str(demo_fig) if demo_fig else "missing",
        }
        if fmt == "json":
            _write_or_print(json.dumps(info, indent=2) + "\n", output_path, dry_run=dry_run)
        else:
            lines = [
                f"{PROJECT_NAME} ({ALIAS} v{VERSION}) Doctor",
                f"  Python              : {info['python']} ({platform.system()})",
                f"  Zero-Dep Core       : OK (stdlib SVG/PNG/AST)",
                f"  Pillow Adapter      : {'installed (4-panel PNG proofs enabled)' if HAS_PILLOW else 'not installed (SVG proof fallback active)'}",
                f"  Matplotlib Adapter  : {'installed (--execute Agg rendering enabled)' if HAS_MATPLOTLIB else 'not installed (AST inspection active)'}",
                f"  Demo Fixture        : {info['demo_fixture']}",
            ]
            _write_or_print("\n".join(lines) + "\n", output_path, dry_run=dry_run)
        return 0

    if cmd == "install-host":
        src = _find_skill_source()
        dest = Path(args.workspace).resolve() / HOST_TARGETS[args.host]
        if dry_run:
            print(f"[dry-run] Would copy {src} -> {dest}")
            return 0
        if dest.exists():
            shutil.rmtree(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        print(f"Installed /figcop skill for {args.host} at {dest}")
        return 0

    if cmd == "style-patch":
        try:
            venue = resolve_venue(venue_id, width_mm, dpi)
        except ValueError as err:
            sys.stderr.write(f"Error: {err}\n")
            return 2
        if args.target:
            ir = load_figure(Path(args.target), execute=execute)
            rules, _, _, _ = evaluate_rules(ir, venue, allow_nonzero_bar=allow_nonzero_bar)
        else:
            from engine.models import FigureIR
            ir = FigureIR(source_path="<generic>", kind="python")
            rules = []
        patches = generate_visual_patches(ir, venue, rules)
        if fmt == "json":
            _write_or_print(json.dumps(patches, indent=2) + "\n", output_path, dry_run=dry_run)
        else:
            out_txt = patches["matplotlib_rcparams"]
            if patches["svg_diff"]:
                out_txt += "\n--- Suggested SVG Diff (data preserved: " + str(patches["data_preserved"]) + ") ---\n" + patches["svg_diff"]
            _write_or_print(out_txt, output_path, dry_run=dry_run)
        return 0

    if cmd == "demo":
        target_path = _find_demo_figure()
        if target_path is None:
            sys.stderr.write("Demo fixture examples/crime-scene-plot/dense_ablation.svg not found.\n")
            return 2
    else:
        target_path = Path(args.target)

    if cmd == "audit" and target_path.is_dir():
        if fmt not in ("terminal", "markdown", "json") or execute or preview_dir:
            sys.stderr.write("Directory audits support terminal, Markdown, and JSON without execution or previews.\n")
            return 2
        try:
            targets = sorted(
                path for path in target_path.iterdir()
                if path.suffix.lower() in {".svg", ".png", ".py"} and not path.is_symlink() and path.is_file()
            )
            if not targets:
                raise ValueError("No SVG, PNG, or Python figures found in the directory.")
            reports = [
                _run_audit(
                    path, venue_id=venue_id, width_mm=width_mm, dpi=dpi,
                    allow_nonzero_bar=allow_nonzero_bar, execute=False, preview_dir=None, dry_run=dry_run,
                )[0]
                for path in targets
            ]
        except (OSError, ValueError) as err:
            sys.stderr.write(f"Error: {err}\n")
            return 2
        _write_or_print(render_batch(reports, fmt), output_path, dry_run=dry_run)
        if any(report.figure_ir.parse_errors and report.figure_ir.kind == "unknown" for report in reports):
            return 2
        return int(fail_under is not None and any(report.score < fail_under for report in reports))

    try:
        report, venue = _run_audit(
            target_path,
            venue_id=venue_id,
            width_mm=width_mm,
            dpi=dpi,
            allow_nonzero_bar=allow_nonzero_bar,
            execute=execute,
            preview_dir=preview_dir or ("." if cmd == "preview" else None),
            dry_run=dry_run,
        )
    except ValueError as err:
        sys.stderr.write(f"Error: {err}\n")
        return 2

    if cmd == "preview":
        msg = (
            f"Generated {report.preview_artifacts.get('mode', 'proof')} contact sheet: "
            f"{report.preview_artifacts.get('path', '(in-memory)')}\n"
        )
        if fmt == "json":
            _write_or_print(json.dumps(report.preview_artifacts, indent=2) + "\n", output_path, dry_run=dry_run)
        elif fmt == "html":
            _write_or_print(render_html_lightbox(report, venue), output_path, dry_run=dry_run)
        else:
            _write_or_print(msg, output_path, dry_run=dry_run)
    else:
        if fmt == "json":
            rendered = render_json(report)
        elif fmt == "markdown":
            rendered = render_markdown(report)
        elif fmt == "html":
            rendered = render_html_lightbox(report, venue)
        else:
            rendered = render_terminal(report, verbose=verbose, quiet=quiet)
        _write_or_print(rendered, output_path, dry_run=dry_run)

    if report.figure_ir.parse_errors and report.figure_ir.kind == "unknown":
        return 2
    if fail_under is not None and report.score < fail_under:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
