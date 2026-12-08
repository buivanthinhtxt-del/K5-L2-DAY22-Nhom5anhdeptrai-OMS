# @status: ACTIVE_SSOT
# @ttl: permanent
# @owner: agent-09
# @created: 2026-12-08
# @expires: never
"""CLI entrypoint for the Day 22 OMS Quality Harness."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from src.oms_harness.dashboard import generate_dashboard
from src.oms_harness.parser import load_lab_context, load_manifest, parse_input
from src.oms_harness.pipeline import audit_payload, run_audit, run_compare
from src.oms_harness.visualizer import generate_visuals


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.oms_harness",
        description="Day 22 OMS Quality Harness: audit, visualize, compare, and dashboard.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # audit
    p_audit = sub.add_parser("audit", help="Run full non-mutating QC audit on a CVAT XML or directory.")
    p_audit.add_argument("--input", required=True, help="Path to CVAT 1.1 XML file, directory of XMLs, or normalized dir.")
    p_audit.add_argument("--manifest", default=None, help="Optional path to images.jsonl manifest.")
    p_audit.add_argument("--config", default="config/lab.yaml", help="Path to lab.yaml config.")
    p_audit.add_argument("--out", default="reports/harness/audit", help="Output directory for JSON/CSV/MD reports.")

    # visualize
    p_vis = sub.add_parser("visualize", help="Render OMS overlays, Pose 17 skeletons, and zoomed inspection crops.")
    p_vis.add_argument("--input", required=True, help="Path to CVAT 1.1 XML file or directory.")
    p_vis.add_argument("--images-dir", default="data/images", help="Directory containing source images.")
    p_vis.add_argument("--manifest", default=None, help="Optional path to images.jsonl manifest.")
    p_vis.add_argument("--config", default="config/lab.yaml", help="Path to lab.yaml config.")
    p_vis.add_argument("--out", default="reports/harness/visuals", help="Output directory for visual evidence.")
    p_vis.add_argument(
        "--enhance-dark",
        action="store_true",
        help="Apply gamma ~0.55 brightness boost for dark SVIRO cabin frames.",
    )

    # compare
    p_cmp = sub.add_parser("compare", help="Compare BEFORE vs AFTER CVAT XML snapshots.")
    p_cmp.add_argument("--before", required=True, help="Path to BEFORE CVAT XML or directory.")
    p_cmp.add_argument("--after", required=True, help="Path to AFTER CVAT XML or directory.")
    p_cmp.add_argument("--images-dir", default="data/images", help="Directory containing source images for side-by-side sheets.")
    p_cmp.add_argument("--manifest", default=None, help="Optional path to images.jsonl manifest.")
    p_cmp.add_argument("--config", default="config/lab.yaml", help="Path to lab.yaml config.")
    p_cmp.add_argument("--out", default="reports/harness/compare", help="Output directory for comparison report and sheets.")
    p_cmp.add_argument("--min-iou", type=float, default=0.5, help="Minimum IoU for matching boxes across snapshots.")
    p_cmp.add_argument("--enhance-dark", action="store_true", help="Apply gamma ~0.55 boost to contact sheets.")

    # dashboard
    p_dash = sub.add_parser("dashboard", help="Build a self-contained Light Mode Fluid HTML dashboard.")
    p_dash.add_argument("--audit-dir", default="reports/harness/audit", help="Directory containing audit_report.json.")
    p_dash.add_argument("--compare-dir", default="reports/harness/compare", help="Optional directory containing compare_report.json.")
    p_dash.add_argument("--visuals-dir", default="reports/harness/visuals", help="Optional directory containing visuals_manifest.json.")
    p_dash.add_argument("--out", default="reports/harness/dashboard.html", help="Output HTML file path.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "audit":
        report = run_audit(
            input_path=args.input,
            manifest_path=args.manifest,
            config_path=args.config,
            out_dir=args.out,
        )
        s = report["summary"]
        dec = report["preliminary_decision"]["status"]
        print(
            f"[audit] images={s['n_images']} boxes={s['n_boxes']} poses={s['n_poses']} "
            f"ERROR={s['n_error']} REVIEW={s['n_review']} INFO={s['n_info']} "
            f"status={dec} -> {Path(args.out).resolve()}"
        )
        return 0

    if args.command == "visualize":
        context = load_lab_context(args.config)
        effective_manifest = args.manifest if args.manifest is not None else context.get("manifest_path")
        manifest = load_manifest(effective_manifest)
        payload = parse_input(args.input, manifest=manifest)
        report = audit_payload(payload, context)
        vis_manifest = generate_visuals(
            payload=payload,
            images_dir=args.images_dir,
            out_dir=args.out,
            context=context,
            issues=report["issues"],
            enhance_dark=args.enhance_dark,
        )
        print(
            f"[visualize] overlays={len(vis_manifest['overlays'])} poses={len(vis_manifest['poses'])} "
            f"crops={len(vis_manifest['crops'])} missing={len(vis_manifest['missing_images'])} "
            f"enhance_dark={args.enhance_dark} -> {Path(args.out).resolve()}"
        )
        return 0

    if args.command == "compare":
        result = run_compare(
            before_path=args.before,
            after_path=args.after,
            manifest_path=args.manifest,
            config_path=args.config,
            out_dir=args.out,
            images_dir=args.images_dir,
            min_iou=args.min_iou,
            enhance_dark=args.enhance_dark,
        )
        d = result["audit_delta"]
        print(
            f"[compare] boxes={d['boxes']:+d} poses={d['poses']:+d} "
            f"ERROR={d['error']:+d} REVIEW={d['review']:+d} "
            f"sheets={len(result['contact_sheets'])} -> {Path(args.out).resolve()}"
        )
        return 0

    if args.command == "dashboard":
        audit_dir = Path(args.audit_dir) if args.audit_dir and Path(args.audit_dir).exists() else None
        compare_dir = Path(args.compare_dir) if args.compare_dir and Path(args.compare_dir).exists() else None
        visuals_dir = Path(args.visuals_dir) if args.visuals_dir and Path(args.visuals_dir).exists() else None
        out_html = generate_dashboard(
            audit_dir=audit_dir,
            compare_dir=compare_dir,
            visuals_dir=visuals_dir,
            out_path=args.out,
        )
        print(f"[dashboard] generated -> {out_html.resolve()}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
