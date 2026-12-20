"""Reporters for Figure Police (`figcop`): terminal, JSON, Markdown, and offline HTML Lightbox."""

from __future__ import annotations

import html
import json
from pathlib import Path

from .contact_sheet import render_svg_proof_markup
from .models import (
    ALIAS,
    AuditReport,
    PROJECT_NAME,
    STATUS_FAIL,
    STATUS_NOT_RUN,
    STATUS_PASS,
    STATUS_UNKNOWN,
    STATUS_WARNING,
    VERSION,
)
from .venue_specs import VenueSpec


def render_terminal(
    report: AuditReport,
    *,
    verbose: bool = False,
    quiet: bool = False,
) -> str:
    """Render terminal verdict report in merciless production-editor voice."""
    if quiet:
        fails = sum(1 for r in report.rules if r.status == STATUS_FAIL)
        warns = sum(1 for r in report.rules if r.status == STATUS_WARNING)
        return (
            f"{ALIAS}: {Path(report.target).name} | "
            f"{report.venue_id} ({report.target_width_mm:.1f} mm) | "
            f"Score {report.score}/100 ({report.verdict}) | "
            f"{fails} FAIL, {warns} WARNING\n"
        )

    lines: list[str] = [
        f"{PROJECT_NAME} ({ALIAS} v{VERSION}) — Production Desk Inspection",
        f"Target : {report.target} [{report.figure_ir.kind.upper()}]",
        f"Venue  : {report.venue_id} ({report.target_width_mm:.1f} mm column, min {report.min_font_pt:.1f}pt, min {report.min_dpi} DPI)",
        f"Print Readiness Score: {report.score}/100  [{report.verdict}]",
        f'Editor Note: "{report.verdict_quip}"',
        "",
    ]

    for rule in report.rules:
        tag = f"[{rule.status:<7}]"
        lines.append(f"{tag} {rule.rule_id} {rule.name}: {rule.message}")
        if verbose or rule.status in (STATUS_FAIL, STATUS_WARNING):
            if rule.location:
                lines.append(f"          Location : {rule.location}")
            if rule.evidence:
                lines.append(f"          Evidence : {rule.evidence}")
            if rule.fix and rule.status != STATUS_PASS:
                lines.append(f"          Fix      : {rule.fix}")

    if report.preview_artifacts.get("path"):
        lines.append("")
        lines.append(
            f"Contact Sheet ({report.preview_artifacts.get('mode', 'proof')}): {report.preview_artifacts['path']}"
        )

    if verbose and report.patch_suggestions.get("data_signature_before"):
        lines.append(
            f"Data Integrity Guard: signature={report.patch_suggestions['data_signature_before']} "
            f"(preserved={report.patch_suggestions.get('data_preserved', True)})"
        )

    return "\n".join(lines) + "\n"


def render_json(report: AuditReport) -> str:
    """Render machine-readable JSON report."""
    return json.dumps(report.to_dict(), indent=2) + "\n"


def render_batch(reports: list[AuditReport], fmt: str) -> str:
    """Summarize each figure and the failing rule with the largest score penalty."""
    rows = []
    for report in reports:
        worst = max(
            (rule for rule in report.rules if rule.status == STATUS_FAIL),
            key=lambda rule: rule.penalty,
            default=None,
        )
        rows.append({
            "figure": Path(report.target).name,
            "score": report.score,
            "worst_rule": {"id": worst.rule_id, "name": worst.name} if worst else None,
        })
    if fmt == "json":
        return json.dumps({"figures": rows}, indent=2) + "\n"

    def label(row: dict) -> str:
        rule = row["worst_rule"]
        return f"{rule['id']} {rule['name']}" if rule else "None"

    if fmt == "markdown":
        lines = ["| Figure | Print Readiness Score | Worst failing rule |", "| --- | ---: | --- |"]
        for row in rows:
            name = html.escape(json.dumps(row["figure"])).replace("|", "&#124;")
            lines.append(f"| {name} | {row['score']}/100 | {label(row)} |")
    else:
        lines = ["Figure | Print Readiness Score | Worst failing rule"]
        for row in rows:
            lines.append(f"{json.dumps(row['figure'])} | {row['score']}/100 | {label(row)}")
    return "\n".join(lines) + "\n"


def render_markdown(report: AuditReport) -> str:
    """Render Markdown audit summary suitable for PR comments or lab notes."""
    lines = [
        f"# {PROJECT_NAME} (`{ALIAS}`) Inspection Report",
        "",
        f"- **Target**: `{report.target}` (`{report.figure_ir.kind}`)",
        f"- **Venue**: `{report.venue_id}` ({report.target_width_mm:.1f} mm, >= {report.min_font_pt:.1f}pt, >= {report.min_dpi} DPI)",
        f"- **Print Readiness Score**: **{report.score}/100** — **{report.verdict}**",
        f"- **Editor Note**: *{report.verdict_quip}*",
        "",
        "## Rule Ledger",
        "",
        "| Rule | Check | Status | Details |",
        "| --- | --- | --- | --- |",
    ]
    for r in report.rules:
        detail = r.message.replace("|", "\\|")
        if r.evidence:
            ev_esc = r.evidence.replace("|", "\\|")
            detail += f" (`{ev_esc}`)"
        lines.append(f"| `{r.rule_id}` | {r.name} | **{r.status}** | {detail} |")

    fixes = [r for r in report.rules if r.status in (STATUS_FAIL, STATUS_WARNING) and r.fix]
    if fixes:
        lines.extend(["", "## Required Fixes", ""])
        for r in fixes:
            lines.append(f"- **{r.rule_id} ({r.name})**: {r.fix}")

    mpl_patch = report.patch_suggestions.get("matplotlib_rcparams", "")
    if mpl_patch:
        lines.extend(["", "## Recommended Matplotlib `rcParams` Patch", "", "```python", mpl_patch.rstrip(), "```"])

    return "\n".join(lines) + "\n"


def render_html_lightbox(report: AuditReport, venue: VenueSpec) -> str:
    """Render single-file offline dark-mode HTML Figure Inspection Lightbox."""
    ir = report.figure_ir
    score_col = "#10B981" if report.score >= 90 else ("#F59E0B" if report.score >= 75 else "#EF4444")
    fails = sum(1 for r in report.rules if r.status == STATUS_FAIL)
    warns = sum(1 for r in report.rules if r.status == STATUS_WARNING)
    passes = sum(1 for r in report.rules if r.status == STATUS_PASS)

    # Primary figure preview markup
    if ir.kind == "svg" and ir.raw_svg_text:
        svg_clean = ir.raw_svg_text
        if "<?xml" in svg_clean:
            svg_clean = svg_clean.split("?>", 1)[-1]
        primary_preview = f'<div class="svg-wrap">{svg_clean}</div>'
    elif ir.raw_data_uri:
        primary_preview = f'<img src="{ir.raw_data_uri}" alt="Figure preview">'
    else:
        primary_preview = (
            f'<div class="ast-card"><h4>Matplotlib AST Inspection</h4>'
            f'<p>Source: <code>{html.escape(Path(ir.source_path).name)}</code></p>'
            f'<p>Colormaps: <code>{html.escape(", ".join(ir.colormaps) or "default")}</code> | '
            f'Figsize: <code>{html.escape(str(ir.script_figsize_in or "default (6.4, 4.8)"))}</code> | '
            f'DPI: <code>{html.escape(str(ir.script_dpi or "default 100"))}</code></p></div>'
        )

    # 4-panel contact sheet proof
    cs_uri = report.preview_artifacts.get("data_uri", "")
    if cs_uri:
        contact_panel_html = f'<img class="proof-png" src="{cs_uri}" alt="4-Panel Contact Sheet">'
    else:
        contact_panel_html = render_svg_proof_markup(ir, venue)

    # Rule tickets HTML
    tickets_html: list[str] = []
    for r in report.rules:
        st_cls = r.status.lower().replace("_", "-")
        ev_html = f'<div class="ev"><strong>Evidence:</strong> <code>{html.escape(r.evidence)}</code></div>' if r.evidence else ""
        fx_html = f'<div class="fx"><strong>Prescription:</strong> {html.escape(r.fix)}</div>' if r.fix and r.status != STATUS_PASS else ""
        tickets_html.append(
            f'<div class="ticket {st_cls}" data-status="{html.escape(r.status)}">'
            f'<div class="t-head"><span class="badge {st_cls}">{html.escape(r.status)}</span>'
            f'<span class="rid">{html.escape(r.rule_id)}</span> '
            f'<strong>{html.escape(r.name)}</strong></div>'
            f'<p class="t-msg">{html.escape(r.message)}</p>{ev_html}{fx_html}</div>'
        )

    mpl_patch = html.escape(report.patch_suggestions.get("matplotlib_rcparams", ""))
    svg_diff = html.escape(report.patch_suggestions.get("svg_diff", "") or "# No SVG structural diff required.")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{PROJECT_NAME} — Figure Inspection Lightbox</title>
<style>
  :root {{
    --bg: #090d16; --panel: #111827; --panel2: #1e293b; --border: #273449;
    --text: #f1f5f9; --muted: #94a3b8; --accent: #38bdf8;
    --pass: #10b981; --fail: #ef4444; --warning: #f59e0b; --not-run: #64748b; --unknown: #a855f7;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; background: var(--bg); color: var(--text); line-height: 1.5; }}
  header {{ padding: 20px 32px; background: #0d1322; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 16px; }}
  .brand h1 {{ margin: 0; font-size: 1.45rem; letter-spacing: -0.02em; }}
  .brand p {{ margin: 4px 0 0; color: var(--muted); font-size: 0.9rem; }}
  .score-card {{ display: flex; align-items: center; gap: 18px; background: var(--panel); border: 1px solid var(--border); padding: 12px 22px; border-radius: 12px; }}
  .score-val {{ font-size: 2.3rem; font-weight: 800; color: {score_col}; }}
  main {{ max-width: 1240px; margin: 0 auto; padding: 24px 32px 60px; }}
  .ruler {{ background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 12px 18px; margin-bottom: 20px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; }}
  .ruler-bar {{ height: 10px; flex: 1; min-width: 220px; border-bottom: 2px solid var(--accent); background: repeating-linear-gradient(90deg, var(--accent) 0 1px, transparent 1px 16px); opacity: 0.75; }}
  .lightbox {{ background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 18px; margin-bottom: 24px; }}
  .toolbar {{ display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 14px; }}
  .toolbar button, .filters button {{ background: var(--panel2); color: var(--text); border: 1px solid var(--border); padding: 7px 14px; border-radius: 999px; cursor: pointer; font-size: 0.84rem; font-weight: 600; }}
  .toolbar button.active, .filters button.active {{ border-color: var(--accent); color: var(--accent); background: #0f2538; }}
  .stage {{ background: #ffffff; color: #0f172a; border-radius: 8px; padding: 16px; min-height: 290px; display: flex; align-items: center; justify-content: center; overflow: auto; }}
  .stage img, .stage svg {{ max-width: 100%; max-height: 460px; height: auto; }}
  .svg-wrap svg {{ width: 100%; max-width: 680px; height: auto; }}
  .mode-grayscale .stage {{ filter: grayscale(100%); }}
  .mode-deut .stage {{ filter: url(#lb-deut); }}
  .mode-prot .stage {{ filter: url(#lb-prot); }}
  .mode-trit .stage {{ filter: url(#lb-trit); }}
  .proof-wrap {{ background: #0b1120; border-radius: 8px; padding: 12px; text-align: center; }}
  .proof-png {{ max-width: 100%; border-radius: 6px; }}
  .proof-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; }}
  .proof-card {{ background: var(--panel2); border: 1px solid var(--border); border-radius: 8px; overflow: hidden; }}
  .proof-label {{ padding: 6px 10px; font-size: 0.8rem; font-weight: 700; color: var(--text); }}
  .proof-stage {{ position: relative; background: #fff; padding: 8px; height: 210px; display: flex; align-items: center; justify-content: center; }}
  .hidden {{ display: none !important; }}
  .grid-two {{ display: grid; grid-template-columns: 1.35fr 1fr; gap: 20px; align-items: start; }}
  @media (max-width: 920px) {{ .grid-two {{ grid-template-columns: 1fr; }} }}
  .ticket {{ background: var(--panel); border: 1px solid var(--border); border-left: 4px solid var(--not-run); border-radius: 8px; padding: 13px 16px; margin-bottom: 10px; }}
  .ticket.fail {{ border-left-color: var(--fail); }}
  .ticket.warning {{ border-left-color: var(--warning); }}
  .ticket.pass {{ border-left-color: var(--pass); }}
  .ticket.unknown {{ border-left-color: var(--unknown); }}
  .badge {{ display: inline-block; padding: 2px 8px; border-radius: 4px; font-size: 0.72rem; font-weight: 800; margin-right: 8px; background: var(--panel2); }}
  .badge.fail {{ color: var(--fail); }} .badge.warning {{ color: var(--warning); }} .badge.pass {{ color: var(--pass); }} .badge.unknown {{ color: var(--unknown); }} .badge.not-run {{ color: var(--muted); }}
  .rid {{ font-family: ui-monospace, monospace; color: var(--accent); font-size: 0.82rem; margin-right: 6px; }}
  .t-msg {{ margin: 6px 0 4px; font-size: 0.92rem; }}
  .ev {{ font-size: 0.82rem; color: #cbd5e1; margin-top: 4px; }}
  .fx {{ font-size: 0.84rem; color: #6ee7b7; margin-top: 4px; }}
  pre {{ background: #030712; border: 1px solid var(--border); padding: 12px; border-radius: 8px; overflow-x: auto; font-size: 0.8rem; color: #e2e8f0; }}
  .ast-card {{ text-align: left; max-width: 560px; }}
</style>
</head>
<body>
<svg width="0" height="0" style="position:absolute">
  <defs>
    <filter id="lb-deut"><feColorMatrix type="matrix" values="0.367 0.861 -0.228 0 0  0.280 0.673 0.047 0 0  -0.012 0.043 0.969 0 0  0 0 0 1 0"/></filter>
    <filter id="lb-prot"><feColorMatrix type="matrix" values="0.152 1.053 -0.205 0 0  0.115 0.786 0.099 0 0  -0.004 -0.048 1.052 0 0  0 0 0 1 0"/></filter>
    <filter id="lb-trit"><feColorMatrix type="matrix" values="1.256 -0.077 -0.179 0 0  -0.078 0.931 0.148 0 0  0.005 0.691 0.304 0 0  0 0 0 1 0"/></filter>
  </defs>
</svg>
<header>
  <div class="brand">
    <h1>{PROJECT_NAME} — Figure Inspection Lightbox</h1>
    <p>Target: <code>{html.escape(report.target)}</code> | Venue: <strong>{html.escape(report.venue_id)}</strong> ({report.target_width_mm:.1f} mm, &ge;{report.min_font_pt:.1f}pt, &ge;{report.min_dpi} DPI)</p>
  </div>
  <div class="score-card">
    <div class="score-val">{report.score}/100</div>
    <div>
      <strong>{html.escape(report.verdict)}</strong><br>
      <span style="color:var(--muted);font-size:0.84rem;">{passes} PASS &middot; {fails} FAIL &middot; {warns} WARNING</span><br>
      <span style="color:var(--muted);font-size:0.82rem;font-style:italic;">"{html.escape(report.verdict_quip)}"</span>
    </div>
  </div>
</header>
<main>
  <div class="ruler">
    <span><strong>Column Ruler:</strong> 0 mm</span>
    <div class="ruler-bar"></div>
    <span>{report.target_width_mm:.1f} mm ({report.target_width_mm / 25.4:.2f} in)</span>
  </div>

  <section class="lightbox" id="lightbox">
    <div class="toolbar">
      <button class="active" onclick="setMode('proof', this)">4-Panel Proof Sheet</button>
      <button onclick="setMode('orig', this)">Original Scale</button>
      <button onclick="setMode('grayscale', this)">Grayscale Printer</button>
      <button onclick="setMode('deut', this)">Deuteranopia</button>
      <button onclick="setMode('prot', this)">Protanopia</button>
      <button onclick="setMode('trit', this)">Tritanopia</button>
    </div>
    <div id="proof-view" class="proof-wrap">{contact_panel_html}</div>
    <div id="single-view" class="stage hidden">{primary_preview}</div>
  </section>

  <div class="grid-two">
    <section>
      <div class="filters" style="margin-bottom:14px;">
        <button class="active" onclick="filterTickets('ALL', this)">All ({len(report.rules)})</button>
        <button onclick="filterTickets('FAIL', this)">Fail ({fails})</button>
        <button onclick="filterTickets('WARNING', this)">Warning ({warns})</button>
        <button onclick="filterTickets('PASS', this)">Pass ({passes})</button>
      </div>
      {"".join(tickets_html)}
    </section>
    <aside>
      <h3 style="margin-top:0;">Non-Destructive Style Patch</h3>
      <p style="color:var(--muted);font-size:0.85rem;">Drop-in Matplotlib <code>rcParams</code> for <code>{html.escape(report.venue_id)}</code> (data signature <code>{html.escape(ir.data_signature or "n/a")}</code> preserved):</p>
      <pre>{mpl_patch}</pre>
      <h3>SVG Layout Diff</h3>
      <pre>{svg_diff}</pre>
    </aside>
  </div>
</main>
<script>
function setMode(mode, btn) {{
  document.querySelectorAll('.toolbar button').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  const proof = document.getElementById('proof-view');
  const single = document.getElementById('single-view');
  const lb = document.getElementById('lightbox');
  lb.classList.remove('mode-grayscale', 'mode-deut', 'mode-prot', 'mode-trit');
  if (mode === 'proof') {{
    proof.classList.remove('hidden');
    single.classList.add('hidden');
  }} else {{
    proof.classList.add('hidden');
    single.classList.remove('hidden');
    if (mode !== 'orig') lb.classList.add('mode-' + mode);
  }}
}}
function filterTickets(status, btn) {{
  document.querySelectorAll('.filters button').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  document.querySelectorAll('.ticket').forEach(el => {{
    el.style.display = (status === 'ALL' || el.dataset.status === status) ? 'block' : 'none';
  }});
}}
</script>
</body>
</html>
"""
