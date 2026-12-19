"""Comprehensive unit tests for Figure Police (`figcop`), including zero-dependency checks."""

from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
ROOT_DIR = TESTS_DIR.parent

# Support running from either gh/tests or figure-police/tests
if (ROOT_DIR / "figure-police" / "scripts" / "figcop.py").is_file():
    SCRIPTS_DIR = ROOT_DIR / "figure-police" / "scripts"
elif (ROOT_DIR / "src" / "figcop.py").is_file():
    SCRIPTS_DIR = ROOT_DIR / "src"
else:
    SCRIPTS_DIR = ROOT_DIR / "skills" / "figcop" / "scripts"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import figcop  # noqa: E402
from engine import contact_sheet, figure_loader  # noqa: E402
from engine.models import (  # noqa: E402
    AuditReport,
    FigureIR,
    STATUS_FAIL,
    STATUS_NOT_RUN,
    STATUS_PASS,
    STATUS_UNKNOWN,
    STATUS_WARNING,
)
from engine.reporters import render_html_lightbox  # noqa: E402
from engine.rules_engine import delta_e_lab, evaluate_rules, simulate_cvd  # noqa: E402
from engine.venue_specs import resolve_venue  # noqa: E402
from engine.visual_fixer import build_svg_diff_patch, generate_visual_patches  # noqa: E402

EXAMPLES_DIR = ROOT_DIR / "examples" / "crime-scene-plot"
CRIME_SVG = EXAMPLES_DIR / "dense_ablation.svg"
CLEAN_SVG = EXAMPLES_DIR / "clean_publication.svg"
MAKE_PLOT = EXAMPLES_DIR / "make_plot.py"
LOW_DPI_PNG = EXAMPLES_DIR / "low_dpi_chart.png"


def _make_minimal_png(path: Path, w: int, h: int, color: tuple[int, int, int] = (255, 255, 255), dpi: int | None = None) -> None:
    """Create a valid RGB PNG using Python stdlib only."""
    def chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    row = b"\x00" + bytes(color) * w
    idat = zlib.compress(row * h)
    parts = [b"\x89PNG\r\n\x1a\n", chunk(b"IHDR", ihdr)]
    if dpi is not None:
        ppu = round(dpi / 0.0254)
        parts.append(chunk(b"pHYs", struct.pack(">IIB", ppu, ppu, 1)))
    parts.append(chunk(b"IDAT", idat))
    parts.append(chunk(b"IEND", b""))
    path.write_bytes(b"".join(parts))


class TestFigurePoliceCore(unittest.TestCase):
    def test_clean_svg_passes_all_applicable_rules(self) -> None:
        venue = resolve_venue("ieee-single")
        ir = figure_loader.load_figure(CLEAN_SVG)
        rules, score, verdict, _ = evaluate_rules(ir, venue)
        by_id = {r.rule_id: r for r in rules}

        self.assertEqual(score, 100, msg=f"Unexpected penalties: {[(r.rule_id, r.status, r.message) for r in rules]}")
        self.assertEqual(verdict, "Press-Ready")
        self.assertEqual(by_id["FIG-01"].status, STATUS_PASS)
        self.assertEqual(by_id["FIG-02"].status, STATUS_PASS)
        self.assertEqual(by_id["FIG-03"].status, STATUS_PASS)
        self.assertEqual(by_id["FIG-04"].status, STATUS_PASS)
        self.assertEqual(by_id["FIG-05"].status, STATUS_PASS)
        self.assertEqual(by_id["FIG-07"].status, STATUS_PASS)
        self.assertEqual(by_id["FIG-08"].status, STATUS_PASS)
        self.assertEqual(by_id["FIG-09"].status, STATUS_PASS)
        self.assertEqual(by_id["FIG-11"].status, STATUS_PASS)
        self.assertEqual(by_id["FIG-12"].status, STATUS_NOT_RUN)

    def test_crime_scene_svg_catches_expected_failures_and_warnings(self) -> None:
        venue = resolve_venue("ieee-single")
        ir = figure_loader.load_figure(CRIME_SVG)
        rules, score, verdict, _ = evaluate_rules(ir, venue)
        by_id = {r.rule_id: r for r in rules}

        self.assertLess(score, 50)
        self.assertEqual(verdict, "Crime Scene on Paper")
        for rid in ("FIG-01", "FIG-02", "FIG-03", "FIG-05", "FIG-07", "FIG-08", "FIG-11"):
            self.assertEqual(by_id[rid].status, STATUS_FAIL, msg=f"{rid} was {by_id[rid].status}: {by_id[rid].message}")
        self.assertEqual(by_id["FIG-04"].status, STATUS_WARNING)
        self.assertEqual(by_id["FIG-09"].status, STATUS_WARNING)

    def test_allow_nonzero_bar_suppresses_fig09_warning(self) -> None:
        venue = resolve_venue("ieee-single")
        ir = figure_loader.load_figure(CRIME_SVG)
        rules, _, _, _ = evaluate_rules(ir, venue, allow_nonzero_bar=True)
        by_id = {r.rule_id: r for r in rules}
        self.assertEqual(by_id["FIG-09"].status, STATUS_PASS)
        self.assertIn("--allow-nonzero-bar", by_id["FIG-09"].message)

    def test_png_stdlib_decoder_and_dpi_check(self) -> None:
        venue = resolve_venue("ieee-single")  # 85 mm = 3.346 in -> >= 1004 px needed for 300 DPI
        if LOW_DPI_PNG.is_file():
            ir = figure_loader.load_png(LOW_DPI_PNG, allow_pillow=False)
            self.assertEqual(ir.metadata.get("decoder"), "stdlib")
            self.assertEqual(ir.width_px, 240.0)
            rules, _, _, _ = evaluate_rules(ir, venue)
            by_id = {r.rule_id: r for r in rules}
            self.assertEqual(by_id["FIG-12"].status, STATUS_FAIL)
            self.assertEqual(by_id["FIG-02"].status, STATUS_FAIL)
            self.assertEqual(by_id["FIG-04"].status, STATUS_UNKNOWN)

        with tempfile.TemporaryDirectory() as tmp:
            hi = Path(tmp) / "high_dpi.png"
            _make_minimal_png(hi, 1100, 700, color=(255, 255, 255), dpi=300)
            ir_hi = figure_loader.load_png(hi, allow_pillow=False)
            rules_hi, _, _, _ = evaluate_rules(ir_hi, venue)
            by_hi = {r.rule_id: r for r in rules_hi}
            self.assertEqual(by_hi["FIG-12"].status, STATUS_PASS)
            self.assertEqual(by_hi["FIG-02"].status, STATUS_PASS)

    def test_matplotlib_ast_checks(self) -> None:
        venue = resolve_venue("ieee-single")
        ir = figure_loader.load_figure(MAKE_PLOT, execute=False)
        rules, score, _, _ = evaluate_rules(ir, venue)
        by_id = {r.rule_id: r for r in rules}

        self.assertLess(score, 60)
        self.assertEqual(by_id["FIG-01"].status, STATUS_FAIL)
        self.assertEqual(by_id["FIG-04"].status, STATUS_WARNING)
        self.assertEqual(by_id["FIG-06"].status, STATUS_FAIL)
        self.assertEqual(by_id["FIG-07"].status, STATUS_FAIL)
        self.assertEqual(by_id["FIG-08"].status, STATUS_FAIL)
        self.assertEqual(by_id["FIG-09"].status, STATUS_WARNING)
        self.assertEqual(by_id["FIG-10"].status, STATUS_WARNING)
        self.assertEqual(by_id["FIG-11"].status, STATUS_WARNING)
        self.assertEqual(by_id["FIG-12"].status, STATUS_FAIL)

    def test_execute_flag_when_matplotlib_absent(self) -> None:
        with mock.patch.object(figure_loader, "HAS_MATPLOTLIB", False):
            ir = figure_loader.load_python_plot(MAKE_PLOT, execute=True)
        self.assertEqual(ir.metadata.get("execute_status"), "matplotlib_not_installed")

    def test_malformed_inputs_do_not_crash(self) -> None:
        venue = resolve_venue("ieee-single")
        with tempfile.TemporaryDirectory() as tmp:
            bad_svg = Path(tmp) / "broken.svg"
            bad_svg.write_text("<svg><unclosed>", encoding="utf-8")
            ir_svg = figure_loader.load_figure(bad_svg)
            self.assertTrue(ir_svg.parse_errors)
            rules, _, _, _ = evaluate_rules(ir_svg, venue)
            self.assertEqual(len(rules), 12)

            bad_png = Path(tmp) / "broken.png"
            bad_png.write_bytes(b"NOT_A_PNG_FILE")
            ir_png = figure_loader.load_png(bad_png, allow_pillow=False)
            self.assertTrue(ir_png.parse_errors)
            rules_p, _, _, _ = evaluate_rules(ir_png, venue)
            self.assertEqual(rules_p[-1].status, STATUS_UNKNOWN)

            bad_py = Path(tmp) / "broken.py"
            bad_py.write_text("def broken(:\n", encoding="utf-8")
            ir_py = figure_loader.load_figure(bad_py)
            self.assertTrue(ir_py.parse_errors)

    def test_visual_fixer_preserves_data_and_non_mutation(self) -> None:
        venue = resolve_venue("ieee-single")
        orig_bytes = CRIME_SVG.read_bytes()
        ir = figure_loader.load_figure(CRIME_SVG)
        rules, _, _, _ = evaluate_rules(ir, venue)
        patches = generate_visual_patches(ir, venue, rules)
        self.assertTrue(patches["data_preserved"])
        self.assertIn("figure.figsize", patches["matplotlib_rcparams"])
        diff, preserved, _ = build_svg_diff_patch(ir, venue)
        self.assertTrue(preserved)
        self.assertIn("#0072B2", diff)
        self.assertEqual(CRIME_SVG.read_bytes(), orig_bytes)

    def test_contact_sheet_stdlib_fallback_and_pillow_mode(self) -> None:
        venue = resolve_venue("ieee-single")
        ir = figure_loader.load_figure(CRIME_SVG)
        rules, _, _, _ = evaluate_rules(ir, venue)

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            svg_res = contact_sheet.generate_contact_sheet(
                ir, venue, rules, output_dir=tdir, allow_pillow=False
            )
            self.assertEqual(svg_res["mode"], "svg-fallback")
            self.assertTrue(Path(svg_res["path"]).is_file())

            if contact_sheet.HAS_PILLOW:
                png_res = contact_sheet.generate_contact_sheet(
                    ir, venue, rules, output_dir=tdir, allow_pillow=True
                )
                self.assertEqual(png_res["mode"], "pillow-png")
                self.assertTrue(Path(png_res["path"]).is_file())
                self.assertTrue(png_res["data_uri"].startswith("data:image/png;base64,"))


class TestTritanopiaCvd(unittest.TestCase):
    def _fig08(self, series_colors):
        venue = resolve_venue("ieee-single")
        rules, _score, _verdict, _quip = evaluate_rules(
            FigureIR(source_path="tritanopia.svg", kind="svg", series_colors=series_colors), venue
        )
        return next(rule for rule in rules if rule.rule_id == "FIG-08")

    def test_blue_yellow_pair_collides_under_tritanopia(self) -> None:
        blue = (153, 204, 204)
        yellow = (153, 204, 51)
        for kind in ("deuteranopia", "protanopia"):
            self.assertGreaterEqual(
                delta_e_lab(simulate_cvd(blue, kind), simulate_cvd(yellow, kind)),
                16,
            )
        self.assertLess(
            delta_e_lab(
                simulate_cvd(blue, "tritanopia"),
                simulate_cvd(yellow, "tritanopia"),
            ),
            16,
        )
        result = self._fig08([("blue", blue), ("yellow", yellow)])
        self.assertEqual(result.status, STATUS_FAIL)
        self.assertIn("tritanopia", result.evidence)

    def test_okabe_ito_palette_passes_fig08(self) -> None:
        result = self._fig08(
            [
                ("blue", (0, 114, 178)),
                ("vermillion", (213, 94, 0)),
                ("green", (0, 158, 115)),
                ("pink", (204, 121, 167)),
            ]
        )
        self.assertEqual(result.status, STATUS_PASS)

    def test_simulate_cvd_rejects_unknown_kind(self) -> None:
        with self.assertRaises(ValueError):
            simulate_cvd((0, 114, 178), "achromatopsia")

    def test_lightbox_has_tritanopia_toggle(self) -> None:
        venue = resolve_venue("ieee-single")
        report = AuditReport(
            target="tritanopia.svg",
            venue_id=venue.venue_id,
            venue_name=venue.name,
            target_width_mm=venue.width_mm,
            min_dpi=venue.min_dpi,
            min_font_pt=venue.min_font_pt,
            fail_font_pt=venue.fail_font_pt,
            score=100,
            verdict="Press-Ready",
            verdict_quip="Clean.",
            rules=[],
            figure_ir=FigureIR(source_path="tritanopia.svg", kind="svg"),
            preview_artifacts={"data_uri": "data:image/png;base64,AA=="},
        )
        html = render_html_lightbox(report, venue)
        self.assertIn(">Tritanopia</button>", html)
        self.assertIn('id="lb-trit"', html)
        self.assertIn("mode-trit", html)


class TestFigcopCLI(unittest.TestCase):
    def test_audit_directory_sorts_and_checks_each_figure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            figures = Path(tmp)
            (figures / "z-clean.svg").write_bytes(CLEAN_SVG.read_bytes())
            (figures / "a-dense.svg").write_bytes(CRIME_SVG.read_bytes())
            (figures / "b-plot.py").write_bytes((EXAMPLES_DIR / "make_plot.py").read_bytes())
            (figures / "c-raster.PNG").write_bytes((EXAMPLES_DIR / "low_dpi_chart.png").read_bytes())
            (figures / "ignore.txt").write_text("not a figure", encoding="utf-8")
            command = [sys.executable, str(SCRIPTS_DIR / "figcop.py"), "audit", tmp, "--fail-under", "90"]
            output = subprocess.run([*command, "--format", "json"], capture_output=True, text=True)
            self.assertEqual(output.returncode, 1, output.stderr)
            rows = json.loads(output.stdout)["figures"]
            self.assertEqual(
                [row["figure"] for row in rows],
                ["a-dense.svg", "b-plot.py", "c-raster.PNG", "z-clean.svg"],
            )
            self.assertLess(rows[0]["score"], 90)
            self.assertGreaterEqual(rows[-1]["score"], 90)
            self.assertTrue(rows[0]["worst_rule"]["id"].startswith("FIG-"))
            for fmt in ("terminal", "markdown"):
                output = subprocess.run([*command, "--format", fmt], capture_output=True, text=True)
                self.assertEqual(output.returncode, 1, output.stderr)
                self.assertIn("Print Readiness Score", output.stdout)
                self.assertIn("a-dense.svg", output.stdout)
                self.assertIn("z-clean.svg", output.stdout)

    def test_cli_subcommands_formats_and_dry_run(self) -> None:
        # --version
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "figcop.py"), "--version"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("Figure Police", proc.stdout)

        # venues --format json
        rc_venues = figcop.main(["venues", "--format", "json"])
        self.assertEqual(rc_venues, 0)

        # doctor
        rc_doc = figcop.main(["doctor"])
        self.assertEqual(rc_doc, 0)

        # demo --fail-under 90 should return 1
        rc_demo = figcop.main(["demo", "--fail-under", "90", "--quiet"])
        self.assertEqual(rc_demo, 1)

        # clean SVG --fail-under 95 should return 0
        rc_clean = figcop.main(["audit", str(CLEAN_SVG), "--venue", "ieee-single", "--fail-under", "95", "--quiet"])
        self.assertEqual(rc_clean, 0)

        # --dry-run must not write files
        with tempfile.TemporaryDirectory() as tmp:
            out_html = Path(tmp) / "should_not_exist.html"
            rc_dry = figcop.main(
                [
                    "audit",
                    str(CRIME_SVG),
                    "--format",
                    "html",
                    "--output",
                    str(out_html),
                    "--preview-dir",
                    tmp,
                    "--dry-run",
                ]
            )
            self.assertEqual(rc_dry, 0)
            self.assertFalse(out_html.exists())

            # Real HTML Lightbox write + JSON + Markdown + config + install-host
            rc_html = figcop.main(
                [
                    "audit",
                    str(CRIME_SVG),
                    "--width-mm",
                    "89",
                    "--dpi",
                    "300",
                    "--format",
                    "html",
                    "--output",
                    str(out_html),
                    "--verbose",
                ]
            )
            self.assertEqual(rc_html, 0)
            html_text = out_html.read_text(encoding="utf-8")
            self.assertIn("Figure Inspection Lightbox", html_text)
            self.assertIn("4-Panel Proof Sheet", html_text)

            out_json = Path(tmp) / "report.json"
            cfg_file = Path(tmp) / "cfg.json"
            cfg_file.write_text(json.dumps({"venue": "neurips", "allow_nonzero_bar": True}), encoding="utf-8")
            rc_json = figcop.main(
                [
                    "audit",
                    str(CRIME_SVG),
                    "--config",
                    str(cfg_file),
                    "--format",
                    "json",
                    "--output",
                    str(out_json),
                ]
            )
            self.assertEqual(rc_json, 0)
            parsed = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(parsed["venue"]["id"], "neurips")

            out_md = Path(tmp) / "report.md"
            rc_md = figcop.main(["audit", str(CLEAN_SVG), "--format", "markdown", "--output", str(out_md)])
            self.assertEqual(rc_md, 0)
            self.assertIn("Press-Ready", out_md.read_text(encoding="utf-8"))

            rc_patch = figcop.main(["style-patch", str(MAKE_PLOT), "--venue", "icml"])
            self.assertEqual(rc_patch, 0)

            ws = Path(tmp) / "ws"
            ws.mkdir()
            rc_host = figcop.main(["install-host", "antigravity", "--workspace", str(ws)])
            self.assertEqual(rc_host, 0)
            self.assertTrue((ws / ".agents" / "skills" / "figcop" / "SKILL.md").is_file())


if __name__ == "__main__":
    unittest.main()
