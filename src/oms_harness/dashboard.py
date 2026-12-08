# @status: ACTIVE_SSOT
# @ttl: permanent
# @owner: agent-09
# @created: 2026-12-08
# @expires: never
"""Self-contained Light Mode, Fluid Layout HTML dashboard generator for OMS Quality Harness."""

from __future__ import annotations

import json
import os
from html import escape
from pathlib import Path
from typing import Any


def _load_json_if_exists(path: Path | None) -> dict[str, Any] | None:
    if path is None or not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _rel_href(from_dir: Path, target: Path) -> str:
    try:
        return Path(os.path.relpath(target.resolve(), from_dir.resolve())).as_posix()
    except ValueError:
        return target.resolve().as_uri()


def _render_bar_rows(mapping: dict[str, int], accent: str = "#2563eb") -> str:
    if not mapping:
        return '<p class="muted">No records available.</p>'
    total = sum(mapping.values()) or 1
    rows: list[str] = []
    for key, count in mapping.items():
        pct = (count / total) * 100.0
        rows.append(
            f"""
            <div class="bar-row">
              <div class="bar-label"><span>{escape(str(key))}</span><strong>{count} ({pct:.1f}%)</strong></div>
              <div class="bar-track"><div class="bar-fill" style="width:{pct:.1f}%;background:{accent};"></div></div>
            </div>
            """
        )
    return "".join(rows)


def _severity_badge(sev: str) -> str:
    cls = {
        "ERROR": "badge-error",
        "REVIEW": "badge-review",
        "INFO": "badge-info",
    }.get(sev.upper(), "badge-info")
    return f'<span class="badge {cls}">{escape(sev.upper())}</span>'


def _decision_badge(status: str) -> str:
    cls = {
        "PRELIMINARY_CLEAN": "status-clean",
        "NEEDS_HUMAN_REVIEW": "status-review",
        "REWORK_LIKELY": "status-rework",
    }.get(status, "status-review")
    return f'<span class="status-pill {cls}">{escape(status)}</span>'


def _render_compare_section(compare_data: dict[str, Any] | None, compare_dir: Path | None, out_dir: Path) -> str:
    if not compare_data:
        return ""
    b_sum = compare_data.get("before_audit_summary") or {}
    a_sum = compare_data.get("after_audit_summary") or {}
    delta = compare_data.get("audit_delta") or {}
    snap = compare_data.get("snapshot_diff") or {}
    snap_summary = snap.get("summary") if isinstance(snap.get("summary"), dict) else {}

    def _fmt_delta(val: int) -> str:
        sign = "+" if val > 0 else ""
        return f"{sign}{val}"

    snap_cards = ""
    for k, v in snap_summary.items():
        if isinstance(v, (int, float, str)):
            snap_cards += f'<div class="mini-stat"><div class="mini-label">{escape(str(k))}</div><div class="mini-val">{escape(str(v))}</div></div>'

    sheets_html = ""
    sheets = compare_data.get("contact_sheets") or []
    if sheets and compare_dir:
        thumbs = []
        for s in sheets:
            href = _rel_href(out_dir, compare_dir / s["path"])
            thumbs.append(
                f"""
                <figure class="thumb-card" onclick="openLightbox('{escape(href)}', 'BEFORE vs AFTER — {escape(s['file_name'])}')">
                  <img src="{escape(href)}" alt="{escape(s['file_name'])}" loading="lazy">
                  <figcaption><strong>{escape(s['file_name'])}</strong> · Boxes: {s.get('before_boxes', 0)} &rarr; {s.get('after_boxes', 0)}</figcaption>
                </figure>
                """
            )
        sheets_html = f'<div class="gallery-grid compare-grid">{"".join(thumbs)}</div>'

    return f"""
    <section class="panel" id="compare-section">
      <div class="panel-header">
        <h2>Before vs After Comparison</h2>
        <span class="muted">Snapshot diff &amp; QC error reduction</span>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>Metric</th><th>Before</th><th>After</th><th>Delta</th></tr>
          </thead>
          <tbody>
            <tr><td>Boxes</td><td>{b_sum.get('n_boxes', 0)}</td><td>{a_sum.get('n_boxes', 0)}</td><td><strong>{_fmt_delta(int(delta.get('boxes', 0)))}</strong></td></tr>
            <tr><td>Poses</td><td>{b_sum.get('n_poses', 0)}</td><td>{a_sum.get('n_poses', 0)}</td><td><strong>{_fmt_delta(int(delta.get('poses', 0)))}</strong></td></tr>
            <tr><td>ERROR</td><td>{b_sum.get('n_error', 0)}</td><td>{a_sum.get('n_error', 0)}</td><td><strong>{_fmt_delta(int(delta.get('error', 0)))}</strong></td></tr>
            <tr><td>REVIEW</td><td>{b_sum.get('n_review', 0)}</td><td>{a_sum.get('n_review', 0)}</td><td><strong>{_fmt_delta(int(delta.get('review', 0)))}</strong></td></tr>
            <tr><td>INFO</td><td>{b_sum.get('n_info', 0)}</td><td>{a_sum.get('n_info', 0)}</td><td><strong>{_fmt_delta(int(delta.get('info', 0)))}</strong></td></tr>
          </tbody>
        </table>
      </div>
      {f'<div class="mini-grid">{snap_cards}</div>' if snap_cards else ''}
      {sheets_html}
    </section>
    """


def _render_gallery_section(visuals_manifest: dict[str, Any] | None, visuals_dir: Path | None, out_dir: Path) -> str:
    if not visuals_manifest or not visuals_dir:
        return """
        <section class="panel" id="gallery-section">
          <div class="panel-header">
            <h2>Visual Evidence Gallery</h2>
            <span class="muted">Run <code>python -m src.oms_harness visualize</code> to generate overlays and crops.</span>
          </div>
        </section>
        """

    overlays = visuals_manifest.get("overlays") or []
    poses = visuals_manifest.get("poses") or []
    crops = visuals_manifest.get("crops") or []

    def _thumb(rel_path: str, title: str, meta: str, group: str) -> str:
        href = _rel_href(out_dir, visuals_dir / rel_path)
        return f"""
        <figure class="thumb-card" data-gallery-group="{escape(group)}" onclick="openLightbox('{escape(href)}', '{escape(title)} — {escape(meta)}')">
          <img src="{escape(href)}" alt="{escape(title)}" loading="lazy">
          <figcaption><strong>{escape(title)}</strong><div class="thumb-meta">{escape(meta)}</div></figcaption>
        </figure>
        """

    cards: list[str] = []
    for item in overlays:
        meta = f"OMS · boxes={item.get('n_boxes', 0)} · E={item.get('n_errors', 0)} · R={item.get('n_reviews', 0)}"
        cards.append(_thumb(item["path"], item["file_name"], meta, "overlays"))
    for item in poses:
        meta = f"Pose 17 · skeletons={item.get('n_poses', 0)}"
        cards.append(_thumb(item["path"], item["file_name"], meta, "poses"))
    for item in crops:
        iss_txt = ", ".join(item.get("issues") or []) or "inspect"
        meta = f"{item.get('label', '')} · seat={item.get('seat') or '-'} · {iss_txt}"
        cards.append(_thumb(item["path"], f"{item['file_name']} ({item['annotation_uid']})", meta, "crops"))

    return f"""
    <section class="panel" id="gallery-section">
      <div class="panel-header">
        <h2>Visual Evidence Gallery</h2>
        <div class="filter-bar">
          <button class="filter-btn active" type="button" onclick="filterGallery('all', this)">All ({len(cards)})</button>
          <button class="filter-btn" type="button" onclick="filterGallery('overlays', this)">OMS Overlays ({len(overlays)})</button>
          <button class="filter-btn" type="button" onclick="filterGallery('poses', this)">Pose 17 ({len(poses)})</button>
          <button class="filter-btn" type="button" onclick="filterGallery('crops', this)">Zoomed Crops ({len(crops)})</button>
        </div>
      </div>
      <div class="gallery-grid" id="gallery-grid">
        {"".join(cards) if cards else '<p class="muted">No images were rendered.</p>'}
      </div>
    </section>
    """


def generate_dashboard(
    audit_dir: str | Path | None = None,
    compare_dir: str | Path | None = None,
    visuals_dir: str | Path | None = None,
    out_path: str | Path = "reports/harness/dashboard.html",
) -> Path:
    """Build a self-contained Light Mode, Fluid Layout HTML dashboard from harness artifacts."""
    out_file = Path(out_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    audit_path = Path(audit_dir) if audit_dir else None
    compare_path = Path(compare_dir) if compare_dir else None
    visuals_path = Path(visuals_dir) if visuals_dir else None

    audit_data = _load_json_if_exists(audit_path / "audit_report.json" if audit_path else None) or {}
    compare_data = _load_json_if_exists(compare_path / "compare_report.json" if compare_path else None)
    visuals_manifest = _load_json_if_exists(visuals_path / "visuals_manifest.json" if visuals_path else None)

    summary = audit_data.get("summary") or {
        "n_images": 0,
        "n_boxes": 0,
        "n_poses": 0,
        "n_issues": 0,
        "n_error": 0,
        "n_review": 0,
        "n_info": 0,
    }
    stats = audit_data.get("stats") or {}
    by_class = stats.get("by_class") or {}
    seat_counts = stats.get("seat_counts") or {}
    age_counts = stats.get("age_counts") or {}
    belt_counts = stats.get("belt_counts") or {}
    occ_counts = stats.get("occluded_counts") or {}
    can_review_counts = stats.get("can_review_counts") or {}
    pose_breakdown = stats.get("pose_breakdown") or {"total_poses": 0, "scopes": {}, "avg_visible_points": 0.0, "avg_occluded_points": 0.0, "avg_outside_points": 0.0}
    issues_by_rule = stats.get("issues_by_rule") or []
    review_queue = audit_data.get("review_queue") or []
    decision = audit_data.get("preliminary_decision") or {
        "status": "NO_AUDIT_DATA",
        "automated_error_rate": 0.0,
        "release_max_error_rate": 0.05,
        "rework_error_rate": 0.10,
        "same_type_rework_count": 3,
        "reasons": ["Run `python -m src.oms_harness audit` to populate audit metrics."],
        "governance_note": "Coach gold scoring and human review govern final Release / Hold / Rework decisions.",
    }
    prov = audit_data.get("provenance") or {}
    short_sha = str(prov.get("export_sha256") or "")[:12] or "n/a"

    class_summary_str = ", ".join(f"{k}: {v}" for k, v in by_class.items()) or "none"

    rule_rows = "".join(
        f"<tr><td>{_severity_badge(r['severity'])}</td><td><code>{escape(r['rule_id'])}</code></td><td><strong>{r['count']}</strong></td></tr>"
        for r in issues_by_rule
    ) or '<tr><td colspan="3" class="muted">No rule findings.</td></tr>'

    queue_rows = "".join(
        f"""
        <tr data-severity="{escape(row['severity'])}">
          <td><strong>{row.get('priority_score', 0)}</strong></td>
          <td>{_severity_badge(row['severity'])}</td>
          <td><code>{escape(row['rule_id'])}</code></td>
          <td><code>{escape(row.get('file_name') or row.get('image_uid', ''))}</code></td>
          <td><code>{escape(', '.join(row.get('annotation_uids') or []))}</code></td>
          <td>{escape(row.get('seat') or '-')}</td>
          <td>{escape(row.get('description') or '')}</td>
        </tr>
        """
        for row in review_queue
    ) or '<tr><td colspan="7" class="muted">Review queue is empty.</td></tr>'

    reasons_html = "".join(f"<li>{escape(r)}</li>" for r in decision.get("reasons") or [])
    compare_html = _render_compare_section(compare_data, compare_path, out_file.parent)
    gallery_html = _render_gallery_section(visuals_manifest, visuals_path, out_file.parent)

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>OMS Quality Harness Dashboard — {escape(str(audit_data.get('lab_id', 'day22-oms')))}</title>
  <style>
    :root {{
      --bg: #f8fafc;
      --surface: #ffffff;
      --surface-alt: #f1f5f9;
      --border: #cbd5e1;
      --border-soft: #e2e8f0;
      --text: #0f172a;
      --text-secondary: #334155;
      --muted: #64748b;
      --blue: #2563eb;
      --purple: #7c3aed;
      --amber: #d97706;
      --red: #dc2626;
      --emerald: #059669;
    }}
    * {{ box-sizing: border-box; }}
    html, body {{
      margin: 0;
      padding: 0;
      width: 100%;
      background: var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
      font-size: 15px;
      line-height: 1.5;
      overflow-x: hidden;
    }}
    .app-shell {{
      width: 100%;
      min-width: 0;
      padding: clamp(16px, 2vw, 36px);
      display: flex;
      flex-direction: column;
      gap: 20px;
    }}
    .topbar {{
      width: 100%;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 20px 24px;
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 16px;
    }}
    .topbar h1 {{
      margin: 0;
      font-size: clamp(22px, 2.2vw, 30px);
      font-weight: 800;
      letter-spacing: -0.02em;
      color: var(--text);
    }}
    .prov-meta {{
      font-size: 14px;
      color: var(--text-secondary);
      margin-top: 4px;
    }}
    .governance-banner {{
      width: 100%;
      background: #eff6ff;
      border: 1px solid #bfdbfe;
      border-left: 5px solid var(--blue);
      border-radius: 8px;
      padding: 14px 18px;
      color: #1e3a8a;
      font-size: 14px;
    }}
    .kpi-grid {{
      width: 100%;
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
      gap: 16px;
    }}
    .kpi-card {{
      background: var(--surface);
      border: 1px solid var(--border-soft);
      border-radius: 10px;
      padding: 18px 20px;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }}
    .kpi-label {{
      font-size: 14px;
      font-weight: 600;
      color: var(--text-secondary);
    }}
    .kpi-value {{
      font-size: 30px;
      font-weight: 800;
      line-height: 1.1;
      color: var(--text);
    }}
    .kpi-sub {{
      font-size: 13px;
      color: var(--muted);
    }}
    .kpi-error .kpi-value {{ color: var(--red); }}
    .kpi-review .kpi-value {{ color: var(--amber); }}
    .kpi-info .kpi-value {{ color: var(--blue); }}
    .fluid-grid-2 {{
      width: 100%;
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(380px, 1fr));
      gap: 20px;
    }}
    .fluid-grid-3 {{
      width: 100%;
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
      gap: 20px;
    }}
    .panel {{
      width: 100%;
      min-width: 0;
      background: var(--surface);
      border: 1px solid var(--border-soft);
      border-radius: 10px;
      padding: 20px 22px;
      display: flex;
      flex-direction: column;
      gap: 16px;
    }}
    .panel-header {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      border-bottom: 1px solid var(--border-soft);
      padding-bottom: 12px;
    }}
    .panel h2 {{
      margin: 0;
      font-size: 19px;
      font-weight: 700;
      color: var(--text);
    }}
    .panel h3 {{
      margin: 0 0 8px 0;
      font-size: 15px;
      font-weight: 700;
      color: var(--text-secondary);
    }}
    .muted {{ color: var(--muted); font-size: 14px; }}
    .status-pill {{
      display: inline-block;
      padding: 6px 14px;
      border-radius: 999px;
      font-weight: 700;
      font-size: 14px;
      border: 1px solid transparent;
    }}
    .status-clean {{ background: #dcfce7; color: #166534; border-color: #86efac; }}
    .status-review {{ background: #fef3c7; color: #92400e; border-color: #fcd34d; }}
    .status-rework {{ background: #fee2e2; color: #991b1b; border-color: #fca5a5; }}
    .badge {{
      display: inline-block;
      padding: 3px 9px;
      border-radius: 6px;
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 0.02em;
    }}
    .badge-error {{ background: #fee2e2; color: #991b1b; }}
    .badge-review {{ background: #fef3c7; color: #92400e; }}
    .badge-info {{ background: #dbeafe; color: #1e40af; }}
    .bar-row {{
      margin-bottom: 10px;
    }}
    .bar-label {{
      display: flex;
      justify-content: space-between;
      font-size: 14px;
      margin-bottom: 4px;
      color: var(--text-secondary);
    }}
    .bar-track {{
      width: 100%;
      height: 10px;
      background: var(--surface-alt);
      border-radius: 6px;
      overflow: hidden;
    }}
    .bar-fill {{
      height: 100%;
      border-radius: 6px;
    }}
    .filter-bar {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px;
    }}
    .filter-btn {{
      height: 38px;
      padding: 0 14px;
      border-radius: 8px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      font-size: 14px;
      font-weight: 600;
      cursor: pointer;
    }}
    .filter-btn:hover {{ background: var(--surface-alt); }}
    .filter-btn.active {{
      background: var(--text);
      color: #ffffff;
      border-color: var(--text);
    }}
    .search-input {{
      height: 38px;
      min-width: 240px;
      padding: 0 12px;
      border-radius: 8px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      font-size: 14px;
    }}
    .table-wrap {{
      width: 100%;
      min-width: 0;
      overflow-x: auto;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 14px;
    }}
    th, td {{
      text-align: left;
      padding: 10px 12px;
      border-bottom: 1px solid var(--border-soft);
      vertical-align: top;
    }}
    th {{
      background: var(--surface-alt);
      font-weight: 700;
      color: var(--text-secondary);
      white-space: nowrap;
    }}
    tr:hover td {{ background: #f8fafc; }}
    code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 13px;
      background: var(--surface-alt);
      padding: 2px 6px;
      border-radius: 4px;
      color: var(--text);
    }}
    .mini-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
      gap: 12px;
    }}
    .mini-stat {{
      background: var(--surface-alt);
      border: 1px solid var(--border-soft);
      border-radius: 8px;
      padding: 12px 14px;
    }}
    .mini-label {{ font-size: 13px; color: var(--text-secondary); }}
    .mini-val {{ font-size: 20px; font-weight: 700; color: var(--text); }}
    .gallery-grid {{
      width: 100%;
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
      gap: 16px;
    }}
    .compare-grid {{
      grid-template-columns: repeat(auto-fill, minmax(420px, 1fr));
    }}
    .thumb-card {{
      margin: 0;
      background: var(--surface);
      border: 1px solid var(--border-soft);
      border-radius: 8px;
      overflow: hidden;
      cursor: pointer;
    }}
    .thumb-card:hover {{ border-color: var(--blue); }}
    .thumb-card img {{
      width: 100%;
      height: 190px;
      object-fit: cover;
      display: block;
      background: #0f172a;
    }}
    .thumb-card figcaption {{
      padding: 10px 12px;
      font-size: 14px;
      color: var(--text);
    }}
    .thumb-meta {{
      font-size: 13px;
      color: var(--muted);
      margin-top: 2px;
    }}
    .lightbox {{
      display: none;
      position: fixed;
      inset: 0;
      background: #0f172a;
      z-index: 9999;
      padding: 24px;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      gap: 14px;
    }}
    .lightbox.open {{ display: flex; }}
    .lightbox-bar {{
      width: 100%;
      display: flex;
      justify-content: space-between;
      align-items: center;
      color: #ffffff;
      font-size: 15px;
      font-weight: 600;
    }}
    .lightbox img {{
      max-width: 96vw;
      max-height: 82vh;
      border-radius: 8px;
      border: 2px solid #334155;
      background: #000000;
    }}
    .close-btn {{
      height: 38px;
      padding: 0 16px;
      border-radius: 8px;
      border: 1px solid #475569;
      background: #1e293b;
      color: #ffffff;
      font-size: 14px;
      font-weight: 700;
      cursor: pointer;
    }}
  </style>
</head>
<body>
  <main class="app-shell">
    <header class="topbar">
      <div>
        <h1>OMS Quality Harness Dashboard</h1>
        <div class="prov-meta">
          Lab: <code>{escape(str(audit_data.get('lab_id', 'day22-oms')))}</code>
          &middot; SHA-256: <code>{escape(short_sha)}</code>
          &middot; Parsed UTC: <code>{escape(str(prov.get('parsed_at_utc', 'n/a')))}</code>
        </div>
      </div>
      <div>{_decision_badge(str(decision.get('status', 'NEEDS_HUMAN_REVIEW')))}</div>
    </header>

    <div class="governance-banner">
      <strong>Governance Reminder:</strong> {escape(str(decision.get('governance_note', '')))}
    </div>

    <section class="kpi-grid">
      <div class="kpi-card">
        <span class="kpi-label">Images Audited</span>
        <span class="kpi-value">{summary.get('n_images', 0)}</span>
        <span class="kpi-sub">Source files: {prov.get('n_files', 0)}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Total OMS Objects</span>
        <span class="kpi-value">{summary.get('n_boxes', 0)}</span>
        <span class="kpi-sub">{escape(class_summary_str)}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Pose 17 Skeletons</span>
        <span class="kpi-value">{summary.get('n_poses', 0)}</span>
        <span class="kpi-sub">Avg visible pts: {pose_breakdown.get('avg_visible_points', 0.0)}</span>
      </div>
      <div class="kpi-card kpi-error">
        <span class="kpi-label">ERROR Findings</span>
        <span class="kpi-value">{summary.get('n_error', 0)}</span>
        <span class="kpi-sub">Structural / schema / layout violations</span>
      </div>
      <div class="kpi-card kpi-review">
        <span class="kpi-label">REVIEW Findings</span>
        <span class="kpi-value">{summary.get('n_review', 0)}</span>
        <span class="kpi-sub">Queued for human visual inspection</span>
      </div>
      <div class="kpi-card kpi-info">
        <span class="kpi-label">INFO Findings</span>
        <span class="kpi-value">{summary.get('n_info', 0)}</span>
        <span class="kpi-sub">Informational diagnostics</span>
      </div>
    </section>

    <section class="fluid-grid-2">
      <div class="panel">
        <div class="panel-header">
          <h2>Rubric Readiness &amp; Preliminary Signal</h2>
          {_decision_badge(str(decision.get('status', 'NEEDS_HUMAN_REVIEW')))}
        </div>
        <div class="mini-grid">
          <div class="mini-stat">
            <div class="mini-label">Automated Error Rate</div>
            <div class="mini-val">{float(decision.get('automated_error_rate', 0.0)) * 100:.2f}%</div>
          </div>
          <div class="mini-stat">
            <div class="mini-label">Release Max Bar</div>
            <div class="mini-val">&le; {float(decision.get('release_max_error_rate', 0.05)) * 100:.1f}%</div>
          </div>
          <div class="mini-stat">
            <div class="mini-label">Rework Trigger</div>
            <div class="mini-val">&ge; {float(decision.get('rework_error_rate', 0.10)) * 100:.1f}%</div>
          </div>
          <div class="mini-stat">
            <div class="mini-label">Same-Type Rework Bar</div>
            <div class="mini-val">{int(decision.get('same_type_rework_count', 3))}x</div>
          </div>
        </div>
        <ul>{reasons_html}</ul>
      </div>

      <div class="panel">
        <div class="panel-header">
          <h2>Errors &amp; Findings by Rule</h2>
          <span class="muted">{len(issues_by_rule)} active rule(s)</span>
        </div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Severity</th><th>Rule ID</th><th>Count</th></tr></thead>
            <tbody>{rule_rows}</tbody>
          </table>
        </div>
      </div>
    </section>

    <section class="fluid-grid-3">
      <div class="panel">
        <div class="panel-header"><h2>Seat Distribution</h2></div>
        {_render_bar_rows(seat_counts, accent="#2563eb")}
      </div>
      <div class="panel">
        <div class="panel-header"><h2>Person Attributes (Age &amp; Belt)</h2></div>
        <h3>Age</h3>
        {_render_bar_rows(age_counts, accent="#7c3aed")}
        <h3>Seatbelt</h3>
        {_render_bar_rows(belt_counts, accent="#059669")}
      </div>
      <div class="panel">
        <div class="panel-header"><h2>Occlusion, Review Flag &amp; Pose Scope</h2></div>
        <h3>Box Occlusion</h3>
        {_render_bar_rows(occ_counts, accent="#d97706")}
        <h3>Person can_review</h3>
        {_render_bar_rows(can_review_counts, accent="#dc2626")}
        <h3>Pose 17 Scope</h3>
        {_render_bar_rows(pose_breakdown.get('scopes') or {}, accent="#2563eb")}
      </div>
    </section>

    <section class="panel" id="review-queue-section">
      <div class="panel-header">
        <h2>Prioritized Review Queue</h2>
        <div class="filter-bar">
          <button class="filter-btn active" type="button" onclick="filterQueue('ALL', this)">All ({len(review_queue)})</button>
          <button class="filter-btn" type="button" onclick="filterQueue('ERROR', this)">ERROR ({summary.get('n_error', 0)})</button>
          <button class="filter-btn" type="button" onclick="filterQueue('REVIEW', this)">REVIEW ({summary.get('n_review', 0)})</button>
          <button class="filter-btn" type="button" onclick="filterQueue('INFO', this)">INFO ({summary.get('n_info', 0)})</button>
          <input class="search-input" id="queue-search" type="search" placeholder="Filter by image, rule, seat, text..." oninput="applyQueueFilters()">
        </div>
      </div>
      <div class="table-wrap">
        <table id="queue-table">
          <thead>
            <tr>
              <th>Priority</th>
              <th>Severity</th>
              <th>Rule</th>
              <th>Image</th>
              <th>Annotation IDs</th>
              <th>Seat</th>
              <th>Description</th>
            </tr>
          </thead>
          <tbody>{queue_rows}</tbody>
        </table>
      </div>
    </section>

    {compare_html}
    {gallery_html}
  </main>

  <div class="lightbox" id="lightbox" onclick="if (event.target === this) closeLightbox()">
    <div class="lightbox-bar">
      <span id="lightbox-caption"></span>
      <button class="close-btn" type="button" onclick="closeLightbox()">Close (Esc)</button>
    </div>
    <img id="lightbox-img" src="" alt="Preview">
  </div>

  <script>
    let currentSeverity = 'ALL';
    function filterQueue(sev, btn) {{
      currentSeverity = sev;
      document.querySelectorAll('#review-queue-section .filter-btn').forEach(b => b.classList.remove('active'));
      if (btn) btn.classList.add('active');
      applyQueueFilters();
    }}
    function applyQueueFilters() {{
      const q = (document.getElementById('queue-search').value || '').toLowerCase();
      document.querySelectorAll('#queue-table tbody tr[data-severity]').forEach(row => {{
        const sevOk = currentSeverity === 'ALL' || row.dataset.severity === currentSeverity;
        const textOk = !q || row.textContent.toLowerCase().includes(q);
        row.style.display = (sevOk && textOk) ? '' : 'none';
      }});
    }}
    function filterGallery(group, btn) {{
      document.querySelectorAll('#gallery-section .filter-btn').forEach(b => b.classList.remove('active'));
      if (btn) btn.classList.add('active');
      document.querySelectorAll('#gallery-grid .thumb-card').forEach(card => {{
        card.style.display = (group === 'all' || card.dataset.galleryGroup === group) ? '' : 'none';
      }});
    }}
    function openLightbox(src, caption) {{
      document.getElementById('lightbox-img').src = src;
      document.getElementById('lightbox-caption').textContent = caption;
      document.getElementById('lightbox').classList.add('open');
    }}
    function closeLightbox() {{
      document.getElementById('lightbox').classList.remove('open');
      document.getElementById('lightbox-img').src = '';
    }}
    document.addEventListener('keydown', (e) => {{
      if (e.key === 'Escape') closeLightbox();
    }});
  </script>
</body>
</html>
"""
    out_file.write_text(html, encoding="utf-8")
    return out_file
