# @status: ACTIVE_SSOT
# @ttl: permanent
# @owner: agent-09
# @created: 2026-12-08
# @expires: never
"""End-to-end OMS Quality Harness audit and comparison pipeline (non-mutating)."""

from __future__ import annotations

import copy
import csv
import inspect
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from src.oms_harness.attributes import inspect_attributes, summarize_attributes
from src.oms_harness.compare import compare_snapshots
from src.oms_harness.geometry import inspect_geometry
from src.oms_harness.parser import load_lab_context, load_manifest, parse_input
from src.oms_harness.pose_inspector import inspect_poses, summarize_poses
from src.oms_harness.seat_rules import inspect_seats, summarize_seat_distribution
from src.oms_harness.visualizer import generate_compare_sheets

SEVERITY_BASE_PRIORITY: dict[str, int] = {
    "ERROR": 100,
    "REVIEW": 50,
    "INFO": 10,
}

RULE_PRIORITY_BOOST: dict[str, int] = {
    "E_SCHEMA": 20,
    "E_BBOX": 20,
    "E_SEAT_LAYOUT": 25,
    "E_POSE_IDS": 20,
    "E_POSE_GEOM": 18,
    "R_CHILD_DRIVER": 22,
    "R_DUP_SEAT": 18,
    "R_BELT_OCC": 15,
    "R_CHILD_REVIEW_FLAG": 14,
    "R_SEAT_BAND_MISMATCH": 14,
    "R_POSE_LR_SWAP": 16,
    "R_SMALL_ITEM": 10,
    "R_PENDING": 8,
    "R_SCOPE": 8,
}


def _call_summary(fn: Any, *candidates: Any) -> dict[str, Any]:
    """Call a sibling summarize_* helper with the exact number of positional args it accepts."""
    try:
        sig = inspect.signature(fn)
        params = [
            p
            for p in sig.parameters.values()
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
        has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values())
        if has_varargs:
            res = fn(*candidates)
        else:
            res = fn(*candidates[: len(params)])
        return res if isinstance(res, dict) else {"value": res}
    except Exception as exc:  # pragma: no cover - defensive guard
        return {"error": str(exc)}


def _normalize_issue(raw: dict[str, Any], images_by_uid: dict[str, dict[str, Any]]) -> dict[str, Any]:
    severity = str(raw.get("severity") or "INFO").upper()
    if severity not in {"ERROR", "REVIEW", "INFO"}:
        severity = "REVIEW"
    rule_id = str(raw.get("rule_id") or "R_UNKNOWN")
    image_uid = str(raw.get("image_uid") or "")
    file_name = raw.get("file_name") or images_by_uid.get(image_uid, {}).get("file_name", "")
    ann_uids = raw.get("annotation_uids")
    if ann_uids is None:
        single = raw.get("annotation_uid")
        ann_uids = [single] if single else []
    elif isinstance(ann_uids, str):
        ann_uids = [ann_uids]
    else:
        ann_uids = [str(u) for u in ann_uids if u]

    priority = SEVERITY_BASE_PRIORITY[severity] + RULE_PRIORITY_BOOST.get(rule_id, 0)
    if raw.get("adult_holding_child_candidate"):
        priority += 5

    normalized = dict(raw)
    normalized.update(
        {
            "rule_id": rule_id,
            "severity": severity,
            "image_uid": image_uid,
            "file_name": file_name,
            "annotation_uids": ann_uids,
            "seat": raw.get("seat") or "",
            "description": str(raw.get("description") or ""),
            "status": raw.get("status") or "open",
            "priority_score": priority,
        }
    )
    return normalized


def _deduplicate_issues(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str, tuple[str, ...], str]] = set()
    unique: list[dict[str, Any]] = []
    for item in issues:
        key = (
            item["rule_id"],
            item["severity"],
            item["image_uid"],
            tuple(sorted(item["annotation_uids"])),
            item["description"],
        )
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def _compute_canonical_stats(
    payload: dict[str, Any],
    issues: list[dict[str, Any]],
    context: dict[str, Any],
) -> dict[str, Any]:
    boxes = payload.get("boxes", [])
    poses = payload.get("poses", [])
    images = payload.get("images", [])

    by_class = Counter(str(b.get("label") or "unknown") for b in boxes)
    seat_counts = Counter(str(b.get("seat") or "missing") for b in boxes)
    person_boxes = [b for b in boxes if b.get("label") == "person"]
    age_counts = Counter(str(b.get("age") or "missing") for b in person_boxes)
    belt_counts = Counter(str(b.get("belt") or "missing") for b in person_boxes)
    occ_counts = Counter(
        "occluded" if b.get("occluded") is True else ("clear" if b.get("occluded") is False else "missing")
        for b in boxes
    )
    can_review_counts = Counter(
        "true" if b.get("can_review") is True else ("false" if b.get("can_review") is False else "missing")
        for b in person_boxes
    )

    pose_scopes = Counter()
    total_visible = 0
    total_occluded = 0
    total_outside = 0
    for pose in poses:
        pts = pose.get("points") or []
        vis = sum(1 for p in pts if p.get("state") == "visible")
        occ = sum(1 for p in pts if p.get("state") == "occluded")
        out = sum(1 for p in pts if p.get("state") == "outside")
        total_visible += vis
        total_occluded += occ
        total_outside += out
        scope = pose.get("scope")
        if not scope:
            head_ok = any(p.get("id") in {1, 2, 3, 4, 5} and p.get("state") in {"visible", "occluded"} for p in pts)
            if vis >= int(context.get("thresholds", {}).get("pose_min_visible", 6)) and head_ok:
                scope = "IN_SCOPE"
            elif head_ok:
                scope = "UNCERTAIN_SCOPE"
            else:
                scope = "OUT_OF_SCOPE"
        pose_scopes[scope] += 1

    issues_by_rule: dict[str, dict[str, Any]] = {}
    for iss in issues:
        rid = iss["rule_id"]
        if rid not in issues_by_rule:
            issues_by_rule[rid] = {"rule_id": rid, "severity": iss["severity"], "count": 0}
        issues_by_rule[rid]["count"] += 1

    issues_by_image: dict[str, dict[str, int]] = defaultdict(lambda: {"ERROR": 0, "REVIEW": 0, "INFO": 0})
    for iss in issues:
        fname = iss.get("file_name") or iss.get("image_uid") or "unknown"
        issues_by_image[fname][iss["severity"]] += 1

    n_poses = len(poses)
    return {
        "counts": {
            "n_images": len(images),
            "n_boxes": len(boxes),
            "n_poses": n_poses,
            "n_issues": len(issues),
            "n_error": sum(1 for i in issues if i["severity"] == "ERROR"),
            "n_review": sum(1 for i in issues if i["severity"] == "REVIEW"),
            "n_info": sum(1 for i in issues if i["severity"] == "INFO"),
            "n_parse_warnings": len(payload.get("warnings", [])),
        },
        "by_class": dict(sorted(by_class.items())),
        "seat_counts": dict(sorted(seat_counts.items())),
        "age_counts": dict(sorted(age_counts.items())),
        "belt_counts": dict(sorted(belt_counts.items())),
        "occluded_counts": dict(sorted(occ_counts.items())),
        "can_review_counts": dict(sorted(can_review_counts.items())),
        "pose_breakdown": {
            "total_poses": n_poses,
            "scopes": dict(sorted(pose_scopes.items())),
            "avg_visible_points": round(total_visible / n_poses, 2) if n_poses else 0.0,
            "avg_occluded_points": round(total_occluded / n_poses, 2) if n_poses else 0.0,
            "avg_outside_points": round(total_outside / n_poses, 2) if n_poses else 0.0,
        },
        "issues_by_rule": sorted(
            issues_by_rule.values(),
            key=lambda r: (-SEVERITY_BASE_PRIORITY.get(r["severity"], 0), -r["count"], r["rule_id"]),
        ),
        "issues_by_image": dict(sorted(issues_by_image.items())),
    }


def _evaluate_preliminary_decision(stats: dict[str, Any], thresholds: dict[str, Any]) -> dict[str, Any]:
    counts = stats["counts"]
    n_objects = max(1, counts["n_boxes"] + counts["n_poses"])
    n_error = counts["n_error"]
    n_review = counts["n_review"]
    error_rate = n_error / n_objects

    release_bar = float(thresholds.get("release_max_error_rate", 0.05))
    rework_bar = float(thresholds.get("rework_error_rate", 0.10))
    same_type_bar = int(thresholds.get("same_type_rework_count", 3))

    repeated_error_rules = [
        r for r in stats["issues_by_rule"] if r["severity"] == "ERROR" and r["count"] >= same_type_bar
    ]

    reasons: list[str] = []
    if n_error > 0 and (error_rate >= rework_bar or repeated_error_rules):
        status = "REWORK_LIKELY"
        if error_rate >= rework_bar:
            reasons.append(f"Automated structural error rate {error_rate:.1%} >= rework bar {rework_bar:.1%}.")
        if repeated_error_rules:
            rule_list = ", ".join(f"{r['rule_id']} ({r['count']}x)" for r in repeated_error_rules)
            reasons.append(f"Repeated ERROR rules (>= {same_type_bar}x): {rule_list}.")
    elif n_error > 0 or n_review > 0:
        status = "NEEDS_HUMAN_REVIEW"
        if n_error > 0:
            reasons.append(f"{n_error} structural ERROR finding(s) must be resolved before release.")
        if n_review > 0:
            reasons.append(f"{n_review} REVIEW item(s) queued for human inspection.")
    else:
        status = "PRELIMINARY_CLEAN"
        reasons.append("Zero automated structural ERROR/REVIEW findings detected.")

    return {
        "status": status,
        "automated_error_rate": round(error_rate, 4),
        "release_max_error_rate": release_bar,
        "rework_error_rate": rework_bar,
        "same_type_rework_count": same_type_bar,
        "repeated_error_rules": repeated_error_rules,
        "reasons": reasons,
        "governance_note": (
            "Preliminary automated QC signal only. Coach gold scoring and human review "
            "govern final Release / Hold / Rework decisions."
        ),
    }


def audit_payload(payload: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    """Run all harness inspectors on a parsed payload without mutating input labels."""
    # Defensive deep copy so no inspector can mutate caller's payload
    safe_payload = copy.deepcopy(payload)
    images_by_uid = {img["image_uid"]: img for img in safe_payload.get("images", [])}
    boxes = safe_payload.get("boxes", [])
    poses = safe_payload.get("poses", [])

    thresholds = context.get("thresholds") or {}
    seat_map = context.get("seat_map") or {}
    pose_schema = context.get("pose_schema") or {}

    raw_issues: list[dict[str, Any]] = []
    raw_issues.extend(inspect_attributes(boxes, images_by_uid))
    raw_issues.extend(inspect_geometry(boxes, images_by_uid, thresholds))
    raw_issues.extend(inspect_seats(boxes, images_by_uid, seat_map))
    raw_issues.extend(inspect_poses(poses, boxes, images_by_uid, seat_map, pose_schema))

    # Surface XML parser warnings as REVIEW/INFO items
    for w in safe_payload.get("warnings", []):
        img_name = w.get("image") or ""
        matched_uid = next(
            (uid for uid, info in images_by_uid.items() if info.get("file_name") == img_name),
            "",
        )
        raw_issues.append(
            {
                "rule_id": "W_PARSE",
                "severity": "REVIEW",
                "image_uid": matched_uid,
                "file_name": img_name,
                "annotation_uids": [],
                "description": str(w.get("problem") or "XML parse warning"),
            }
        )

    normalized = [_normalize_issue(item, images_by_uid) for item in raw_issues]
    deduped = _deduplicate_issues(normalized)
    review_queue = sorted(
        deduped,
        key=lambda r: (-r["priority_score"], r["file_name"], r["rule_id"], ",".join(r["annotation_uids"])),
    )

    stats = _compute_canonical_stats(safe_payload, review_queue, context)
    sibling_summaries = {
        "seat_distribution": _call_summary(summarize_seat_distribution, boxes, seat_map),
        "attributes": _call_summary(summarize_attributes, boxes),
        "poses": _call_summary(summarize_poses, poses, pose_schema),
    }
    decision = _evaluate_preliminary_decision(stats, thresholds)

    return {
        "lab_id": context.get("lab", {}).get("lab_id", "day22-oms"),
        "provenance": safe_payload.get("provenance", {}),
        "summary": stats["counts"],
        "stats": stats,
        "sibling_summaries": sibling_summaries,
        "preliminary_decision": decision,
        "issues": review_queue,
        "review_queue": review_queue,
    }


def _render_audit_markdown(report: dict[str, Any]) -> str:
    counts = report["summary"]
    decision = report["preliminary_decision"]
    prov = report.get("provenance", {})
    stats = report["stats"]

    lines = [
        f"# OMS Quality Harness Audit Report ({report.get('lab_id', 'day22-oms')})",
        "",
        f"- **Source:** `{prov.get('source', '')}`",
        f"- **SHA-256:** `{prov.get('export_sha256', '')}`",
        f"- **Parsed UTC:** `{prov.get('parsed_at_utc', '')}`",
        f"- **Preliminary Status:** **{decision['status']}**",
        f"- **Governance Note:** {decision['governance_note']}",
        "",
        "## Overview",
        "",
        "| Metric | Value |",
        "| :--- | ---: |",
        f"| Images | {counts['n_images']} |",
        f"| Boxes | {counts['n_boxes']} |",
        f"| Poses | {counts['n_poses']} |",
        f"| ERROR | {counts['n_error']} |",
        f"| REVIEW | {counts['n_review']} |",
        f"| INFO | {counts['n_info']} |",
        "",
        "## Class & Seat Distribution",
        "",
        f"- **By Class:** `{json.dumps(stats['by_class'], ensure_ascii=False)}`",
        f"- **By Seat:** `{json.dumps(stats['seat_counts'], ensure_ascii=False)}`",
        f"- **Person Age:** `{json.dumps(stats['age_counts'], ensure_ascii=False)}`",
        f"- **Person Belt:** `{json.dumps(stats['belt_counts'], ensure_ascii=False)}`",
        f"- **Pose Scopes:** `{json.dumps(stats['pose_breakdown']['scopes'], ensure_ascii=False)}`",
        "",
        "## Findings by Rule",
        "",
        "| Severity | Rule ID | Count |",
        "| :--- | :--- | ---: |",
    ]
    for rule in stats["issues_by_rule"]:
        lines.append(f"| {rule['severity']} | `{rule['rule_id']}` | {rule['count']} |")
    if not stats["issues_by_rule"]:
        lines.append("| - | None | 0 |")

    lines.extend(
        [
            "",
            "## Top Priority Review Queue (up to 30)",
            "",
            "| Priority | Severity | Rule | Image | IDs | Seat | Description |",
            "| ---: | :--- | :--- | :--- | :--- | :--- | :--- |",
        ]
    )
    for row in report["review_queue"][:30]:
        ids = ", ".join(row["annotation_uids"])
        desc = row["description"].replace("|", "\\|")
        lines.append(
            f"| {row['priority_score']} | {row['severity']} | `{row['rule_id']}` | "
            f"`{row['file_name'] or row['image_uid']}` | `{ids}` | {row['seat']} | {desc} |"
        )
    if not report["review_queue"]:
        lines.append("| - | - | - | - | - | - | Queue is empty |")

    lines.append("")
    return "\n".join(lines)


def write_audit_outputs(report: dict[str, Any], out_dir: str | Path) -> Path:
    dest = Path(out_dir)
    dest.mkdir(parents=True, exist_ok=True)

    (dest / "audit_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (dest / "summary.json").write_text(
        json.dumps(
            {
                "lab_id": report["lab_id"],
                "provenance": report["provenance"],
                "summary": report["summary"],
                "preliminary_decision": report["preliminary_decision"],
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (dest / "issues.json").write_text(
        json.dumps(report["issues"], indent=2, ensure_ascii=False), encoding="utf-8"
    )

    with (dest / "review_queue.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            ("priority_score", "severity", "rule_id", "file_name", "image_uid", "annotation_uids", "seat", "description", "status")
        )
        for row in report["review_queue"]:
            writer.writerow(
                (
                    row["priority_score"],
                    row["severity"],
                    row["rule_id"],
                    row["file_name"],
                    row["image_uid"],
                    "|".join(row["annotation_uids"]),
                    row["seat"],
                    row["description"],
                    row["status"],
                )
            )

    (dest / "audit_summary.md").write_text(_render_audit_markdown(report), encoding="utf-8")
    return dest


def run_audit(
    input_path: str | Path,
    manifest_path: str | Path | None = None,
    config_path: str | Path = "config/lab.yaml",
    out_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Parse CVAT XML/dir, run full quality audit, and optionally write JSON/CSV/MD reports."""
    context = load_lab_context(config_path)
    effective_manifest = manifest_path if manifest_path is not None else context.get("manifest_path")
    manifest = load_manifest(effective_manifest)
    payload = parse_input(input_path, manifest=manifest)
    report = audit_payload(payload, context)
    if out_dir is not None:
        write_audit_outputs(report, out_dir)
    return report


def _render_compare_markdown(compare_result: dict[str, Any]) -> str:
    b_sum = compare_result["before_audit_summary"]
    a_sum = compare_result["after_audit_summary"]
    delta = compare_result["audit_delta"]
    lines = [
        "# OMS Quality Harness — Before vs After Comparison",
        "",
        f"- **Before:** `{compare_result['before_provenance'].get('source', '')}`",
        f"- **After:** `{compare_result['after_provenance'].get('source', '')}`",
        "",
        "## Audit Delta",
        "",
        "| Metric | Before | After | Delta |",
        "| :--- | ---: | ---: | ---: |",
        f"| Boxes | {b_sum['n_boxes']} | {a_sum['n_boxes']} | {delta['boxes']:+d} |",
        f"| Poses | {b_sum['n_poses']} | {a_sum['n_poses']} | {delta['poses']:+d} |",
        f"| ERROR | {b_sum['n_error']} | {a_sum['n_error']} | {delta['error']:+d} |",
        f"| REVIEW | {b_sum['n_review']} | {a_sum['n_review']} | {delta['review']:+d} |",
        f"| INFO | {b_sum['n_info']} | {a_sum['n_info']} | {delta['info']:+d} |",
        "",
        "## Snapshot Diff Summary",
        "",
        "```json",
        json.dumps(compare_result.get("snapshot_diff", {}).get("summary", compare_result.get("snapshot_diff", {})), indent=2, ensure_ascii=False),
        "```",
        "",
    ]
    return "\n".join(lines)


def run_compare(
    before_path: str | Path,
    after_path: str | Path,
    manifest_path: str | Path | None = None,
    config_path: str | Path = "config/lab.yaml",
    out_dir: str | Path | None = None,
    images_dir: str | Path | None = None,
    min_iou: float = 0.5,
    enhance_dark: bool = False,
) -> dict[str, Any]:
    """Compare BEFORE vs AFTER snapshots (diff + audit deltas + optional side-by-side sheets)."""
    context = load_lab_context(config_path)
    effective_manifest = manifest_path if manifest_path is not None else context.get("manifest_path")
    manifest = load_manifest(effective_manifest)

    before_payload = parse_input(before_path, manifest=manifest)
    after_payload = parse_input(after_path, manifest=manifest)

    before_audit = audit_payload(before_payload, context)
    after_audit = audit_payload(after_payload, context)
    snapshot_diff = compare_snapshots(before_payload, after_payload, min_iou=min_iou)

    b_sum = before_audit["summary"]
    a_sum = after_audit["summary"]
    result: dict[str, Any] = {
        "before_provenance": before_payload["provenance"],
        "after_provenance": after_payload["provenance"],
        "before_audit_summary": b_sum,
        "after_audit_summary": a_sum,
        "audit_delta": {
            "boxes": a_sum["n_boxes"] - b_sum["n_boxes"],
            "poses": a_sum["n_poses"] - b_sum["n_poses"],
            "error": a_sum["n_error"] - b_sum["n_error"],
            "review": a_sum["n_review"] - b_sum["n_review"],
            "info": a_sum["n_info"] - b_sum["n_info"],
        },
        "snapshot_diff": snapshot_diff,
        "contact_sheets": [],
    }

    if out_dir is not None:
        dest = Path(out_dir)
        dest.mkdir(parents=True, exist_ok=True)
        effective_images_dir = images_dir if images_dir is not None else context.get("images_dir")
        if effective_images_dir and Path(effective_images_dir).is_dir():
            result["contact_sheets"] = generate_compare_sheets(
                before_payload,
                after_payload,
                effective_images_dir,
                dest,
                context,
                before_issues=before_audit["issues"],
                after_issues=after_audit["issues"],
                enhance_dark=enhance_dark,
            )
        (dest / "compare_report.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (dest / "compare_summary.md").write_text(_render_compare_markdown(result), encoding="utf-8")

    return result
