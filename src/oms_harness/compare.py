# @status: ACTIVE_SSOT
# @ttl: permanent
# @owner: agent-08
# @created: 2026-12-08
# @expires: never
"""Snapshot comparison for Day 22 OMS & Pose 17 independent 2-pass review.

Compares normalized before/after annotation payloads (images, boxes, poses, provenance)
and emits structured review-queue disagreements ready for ``qc/review_log.csv``.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Sequence

BBOX_SHIFT_IOU_THRESHOLD = 0.95
POSE_SHIFT_PX_THRESHOLD = 5.0
POSE_OCCLUDED_TOL_PX = 20.0
BOX_ATTR_KEYS = ("seat", "age", "belt", "can_review", "occluded")
VISIBLE_OR_OCCLUDED = {"visible", "occluded"}
PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def box_iou(bbox_a: Sequence[float | int], bbox_b: Sequence[float | int]) -> float:
    """Compute IoU for two ``[x1, y1, x2, y2]`` boxes; returns 0.0 on invalid/empty boxes."""
    if len(bbox_a) != 4 or len(bbox_b) != 4:
        return 0.0
    ax1, ay1, ax2, ay2 = (float(v) for v in bbox_a)
    bx1, by1, bx2, by2 = (float(v) for v in bbox_b)
    if not all(math.isfinite(v) for v in (ax1, ay1, ax2, ay2, bx1, by1, bx2, by2)):
        return 0.0
    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)
    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter
    if union <= 0.0:
        return 0.0
    return inter / union


def _norm_attr(key: str, value: Any) -> Any:
    if value == "":
        return None
    if key in {"can_review", "occluded"} and isinstance(value, str):
        low = value.strip().lower()
        if low in {"true", "1"}:
            return True
        if low in {"false", "0"}:
            return False
    return value


def _box_uid(box: dict, fallback_idx: int) -> str:
    uid = box.get("annotation_uid") or box.get("id")
    return str(uid) if uid is not None else f"box-{fallback_idx}"


def _pose_uid(pose: dict, fallback_idx: int) -> str:
    uid = pose.get("annotation_uid") or pose.get("id")
    return str(uid) if uid is not None else f"pose-{fallback_idx}"


def _match_boxes_for_image(
    before_boxes: list[dict],
    after_boxes: list[dict],
    min_iou: float,
) -> tuple[list[dict], list[dict], list[dict]]:
    """Greedy 1-to-1 IoU matching (cross-class allowed) with deterministic tie-break."""
    candidates: list[tuple[float, str, str, int, int, float]] = []
    for bi, b_box in enumerate(before_boxes):
        b_uid = _box_uid(b_box, bi)
        b_rect = b_box.get("bbox") or []
        for ai, a_box in enumerate(after_boxes):
            a_uid = _box_uid(a_box, ai)
            a_rect = a_box.get("bbox") or []
            score = box_iou(b_rect, a_rect)
            if score >= min_iou:
                candidates.append((-score, b_uid, a_uid, bi, ai, score))
    candidates.sort()

    used_b: set[int] = set()
    used_a: set[int] = set()
    matched: list[dict] = []
    for _neg, _b_uid, _a_uid, bi, ai, score in candidates:
        if bi in used_b or ai in used_a:
            continue
        used_b.add(bi)
        used_a.add(ai)
        matched.append({"before": before_boxes[bi], "after": after_boxes[ai], "iou": score})

    removed = [before_boxes[i] for i in range(len(before_boxes)) if i not in used_b]
    added = [after_boxes[i] for i in range(len(after_boxes)) if i not in used_a]
    return matched, removed, added


def _match_poses_for_image(
    before_poses: list[dict],
    after_poses: list[dict],
) -> tuple[list[dict], list[dict], list[dict]]:
    """Match poses per image by ``seat`` and order within the same seat."""
    b_by_seat: dict[str | None, list[dict]] = defaultdict(list)
    a_by_seat: dict[str | None, list[dict]] = defaultdict(list)
    for pose in before_poses:
        b_by_seat[pose.get("seat") or None].append(pose)
    for pose in after_poses:
        a_by_seat[pose.get("seat") or None].append(pose)

    matched: list[dict] = []
    removed: list[dict] = []
    added: list[dict] = []
    seat_keys = sorted(set(b_by_seat) | set(a_by_seat), key=lambda s: (s is None, str(s)))
    for seat in seat_keys:
        b_list = b_by_seat.get(seat, [])
        a_list = a_by_seat.get(seat, [])
        common = min(len(b_list), len(a_list))
        for idx in range(common):
            matched.append({"before": b_list[idx], "after": a_list[idx], "seat": seat})
        removed.extend(b_list[common:])
        added.extend(a_list[common:])
    return matched, removed, added


def _compare_pose_points(before_pose: dict, after_pose: dict) -> tuple[list[dict], list[dict]]:
    """Compare keypoint states and visible/occluded Euclidean shifts (> 5.0 px)."""
    b_pts = {pt.get("id"): pt for pt in (before_pose.get("points") or []) if pt.get("id") is not None}
    a_pts = {pt.get("id"): pt for pt in (after_pose.get("points") or []) if pt.get("id") is not None}
    all_ids = sorted(set(b_pts) | set(a_pts), key=lambda pid: int(pid))

    state_changes: list[dict] = []
    keypoint_shifts: list[dict] = []
    for pid in all_ids:
        bp = b_pts.get(pid)
        ap = a_pts.get(pid)
        b_state = bp.get("state") if bp else None
        a_state = ap.get("state") if ap else None
        if b_state != a_state:
            state_changes.append({
                "id": pid,
                "before_state": b_state,
                "after_state": a_state,
            })
        if bp is None or ap is None:
            continue
        if b_state not in VISIBLE_OR_OCCLUDED or a_state not in VISIBLE_OR_OCCLUDED:
            continue
        bx, by = bp.get("x"), bp.get("y")
        ax, ay = ap.get("x"), ap.get("y")
        if bx is None or by is None or ax is None or ay is None:
            continue
        bx_f, by_f, ax_f, ay_f = float(bx), float(by), float(ax), float(ay)
        if not all(math.isfinite(v) for v in (bx_f, by_f, ax_f, ay_f)):
            continue
        dist = math.hypot(ax_f - bx_f, ay_f - by_f)
        if dist > POSE_SHIFT_PX_THRESHOLD:
            keypoint_shifts.append({
                "id": pid,
                "before_state": b_state,
                "after_state": a_state,
                "distance_px": round(dist, 3),
                "before_xy": [round(bx_f, 2), round(by_f, 2)],
                "after_xy": [round(ax_f, 2), round(ay_f, 2)],
            })
    return state_changes, keypoint_shifts


def _format_box_tag(box: dict) -> str:
    label = box.get("label", "?")
    seat = box.get("seat")
    return f"{label}(seat={seat})" if seat else str(label)


def _make_disagreement(
    *,
    image_uid: str,
    file_name: str,
    kind: str,
    before_uid: str | None,
    after_uid: str | None,
    summary: str,
    priority: str,
) -> dict:
    return {
        "image_uid": image_uid,
        "file_name": file_name,
        "kind": kind,
        "before_uid": before_uid,
        "after_uid": after_uid,
        "summary": summary,
        "priority": priority,
    }


def compare_snapshots(
    before_payload: dict,
    after_payload: dict,
    min_iou: float = 0.5,
) -> dict:
    """Compare normalized before/after annotation snapshots for independent review.

    Args:
        before_payload: Normalized snapshot dict with ``images``, ``boxes``, ``poses``, ``provenance``.
        after_payload: Normalized snapshot dict with ``images``, ``boxes``, ``poses``, ``provenance``.
        min_iou: Minimum IoU threshold for greedy 1-to-1 cross-class box matching.

    Returns:
        Structured comparison report with ``provenance``, ``summary``, ``box_diffs``,
        ``pose_diffs``, ``per_image``, and ``disagreements``.
    """
    if not 0.0 < float(min_iou) <= 1.0:
        raise ValueError(f"min_iou must be in (0, 1], got {min_iou!r}")

    before_images = before_payload.get("images") or []
    after_images = after_payload.get("images") or []
    before_boxes = before_payload.get("boxes") or []
    after_boxes = after_payload.get("boxes") or []
    before_poses = before_payload.get("poses") or []
    after_poses = after_payload.get("poses") or []

    file_names: dict[str, str] = {}
    for row in before_images:
        uid = row.get("image_uid")
        if uid:
            file_names[uid] = row.get("file_name") or row.get("name") or uid
    for row in after_images:
        uid = row.get("image_uid")
        if uid:
            file_names[uid] = row.get("file_name") or row.get("name") or file_names.get(uid, uid)

    b_boxes_by_img: dict[str, list[dict]] = defaultdict(list)
    a_boxes_by_img: dict[str, list[dict]] = defaultdict(list)
    b_poses_by_img: dict[str, list[dict]] = defaultdict(list)
    a_poses_by_img: dict[str, list[dict]] = defaultdict(list)

    for box in before_boxes:
        b_boxes_by_img[box["image_uid"]].append(box)
    for box in after_boxes:
        a_boxes_by_img[box["image_uid"]].append(box)
    for pose in before_poses:
        b_poses_by_img[pose["image_uid"]].append(pose)
    for pose in after_poses:
        a_poses_by_img[pose["image_uid"]].append(pose)

    all_image_uids = sorted(
        set(file_names)
        | set(b_boxes_by_img)
        | set(a_boxes_by_img)
        | set(b_poses_by_img)
        | set(a_poses_by_img)
    )

    matched_boxes_count = 0
    added_boxes_count = 0
    removed_boxes_count = 0
    class_changes_count = 0
    attr_changes_count = 0
    bbox_shifts_count = 0
    pose_diffs_count = 0
    matched_poses_count = 0
    added_poses_count = 0
    removed_poses_count = 0

    matched_box_records: list[dict] = []
    added_box_records: list[dict] = []
    removed_box_records: list[dict] = []
    matched_pose_records: list[dict] = []
    added_pose_records: list[dict] = []
    removed_pose_records: list[dict] = []
    per_image_records: list[dict] = []
    disagreements: list[dict] = []

    for image_uid in all_image_uids:
        file_name = file_names.get(image_uid, image_uid)
        img_disagreements_start = len(disagreements)

        matched_b, removed_b, added_b = _match_boxes_for_image(
            b_boxes_by_img.get(image_uid, []),
            a_boxes_by_img.get(image_uid, []),
            float(min_iou),
        )

        for idx, b_box in enumerate(removed_b):
            removed_boxes_count += 1
            b_uid = _box_uid(b_box, idx)
            removed_box_records.append({
                "image_uid": image_uid,
                "file_name": file_name,
                "before_uid": b_uid,
                "label": b_box.get("label"),
                "seat": b_box.get("seat"),
                "bbox": b_box.get("bbox"),
            })
            disagreements.append(_make_disagreement(
                image_uid=image_uid,
                file_name=file_name,
                kind="box_removed",
                before_uid=b_uid,
                after_uid=None,
                summary=f"Box removed in after: {_format_box_tag(b_box)} bbox={b_box.get('bbox')}",
                priority="high",
            ))

        for idx, a_box in enumerate(added_b):
            added_boxes_count += 1
            a_uid = _box_uid(a_box, idx)
            added_box_records.append({
                "image_uid": image_uid,
                "file_name": file_name,
                "after_uid": a_uid,
                "label": a_box.get("label"),
                "seat": a_box.get("seat"),
                "bbox": a_box.get("bbox"),
            })
            disagreements.append(_make_disagreement(
                image_uid=image_uid,
                file_name=file_name,
                kind="box_added",
                before_uid=None,
                after_uid=a_uid,
                summary=f"Box added in after: {_format_box_tag(a_box)} bbox={a_box.get('bbox')}",
                priority="high",
            ))

        for idx, pair in enumerate(matched_b):
            matched_boxes_count += 1
            b_box = pair["before"]
            a_box = pair["after"]
            iou_val = float(pair["iou"])
            b_uid = _box_uid(b_box, idx)
            a_uid = _box_uid(a_box, idx)

            b_label = b_box.get("label")
            a_label = a_box.get("label")
            label_changed = b_label != a_label

            attr_diffs: dict[str, dict[str, Any]] = {}
            for key in BOX_ATTR_KEYS:
                b_val = _norm_attr(key, b_box.get(key))
                a_val = _norm_attr(key, a_box.get(key))
                if b_val != a_val:
                    attr_diffs[key] = {"before": b_val, "after": a_val}

            b_rect = [float(v) for v in (b_box.get("bbox") or [0, 0, 0, 0])]
            a_rect = [float(v) for v in (a_box.get("bbox") or [0, 0, 0, 0])]
            bbox_delta = [round(av - bv, 3) for bv, av in zip(b_rect, a_rect)]
            is_bbox_shift = iou_val < BBOX_SHIFT_IOU_THRESHOLD

            matched_box_records.append({
                "image_uid": image_uid,
                "file_name": file_name,
                "before_uid": b_uid,
                "after_uid": a_uid,
                "iou": round(iou_val, 6),
                "before_label": b_label,
                "after_label": a_label,
                "class_changed": label_changed,
                "attr_diffs": attr_diffs,
                "bbox_shift": is_bbox_shift,
                "bbox_delta": bbox_delta,
            })

            if label_changed:
                class_changes_count += 1
                disagreements.append(_make_disagreement(
                    image_uid=image_uid,
                    file_name=file_name,
                    kind="class_change",
                    before_uid=b_uid,
                    after_uid=a_uid,
                    summary=f"Class changed {b_label!r} -> {a_label!r} (IoU={iou_val:.3f})",
                    priority="high",
                ))

            if attr_diffs:
                attr_changes_count += 1
                diff_parts = [f"{k}: {v['before']!r}->{v['after']!r}" for k, v in attr_diffs.items()]
                priority = "high" if ("seat" in attr_diffs or "age" in attr_diffs) else "medium"
                disagreements.append(_make_disagreement(
                    image_uid=image_uid,
                    file_name=file_name,
                    kind="attr_change",
                    before_uid=b_uid,
                    after_uid=a_uid,
                    summary=f"Attribute diff on {a_label}: " + "; ".join(diff_parts),
                    priority=priority,
                ))

            if is_bbox_shift:
                bbox_shifts_count += 1
                priority = "medium" if iou_val < 0.85 else "low"
                disagreements.append(_make_disagreement(
                    image_uid=image_uid,
                    file_name=file_name,
                    kind="bbox_shift",
                    before_uid=b_uid,
                    after_uid=a_uid,
                    summary=f"BBox shifted on {a_label} (IoU={iou_val:.3f} < {BBOX_SHIFT_IOU_THRESHOLD:.2f}, delta={bbox_delta})",
                    priority=priority,
                ))

        matched_p, removed_p, added_p = _match_poses_for_image(
            b_poses_by_img.get(image_uid, []),
            a_poses_by_img.get(image_uid, []),
        )

        for idx, b_pose in enumerate(removed_p):
            removed_poses_count += 1
            pose_diffs_count += 1
            b_uid = _pose_uid(b_pose, idx)
            seat = b_pose.get("seat")
            removed_pose_records.append({
                "image_uid": image_uid,
                "file_name": file_name,
                "before_uid": b_uid,
                "seat": seat,
            })
            disagreements.append(_make_disagreement(
                image_uid=image_uid,
                file_name=file_name,
                kind="pose_removed",
                before_uid=b_uid,
                after_uid=None,
                summary=f"Pose skeleton removed in after (seat={seat})",
                priority="high",
            ))

        for idx, a_pose in enumerate(added_p):
            added_poses_count += 1
            pose_diffs_count += 1
            a_uid = _pose_uid(a_pose, idx)
            seat = a_pose.get("seat")
            added_pose_records.append({
                "image_uid": image_uid,
                "file_name": file_name,
                "after_uid": a_uid,
                "seat": seat,
            })
            disagreements.append(_make_disagreement(
                image_uid=image_uid,
                file_name=file_name,
                kind="pose_added",
                before_uid=None,
                after_uid=a_uid,
                summary=f"Pose skeleton added in after (seat={seat})",
                priority="high",
            ))

        for idx, pair in enumerate(matched_p):
            matched_poses_count += 1
            b_pose = pair["before"]
            a_pose = pair["after"]
            seat = pair["seat"]
            b_uid = _pose_uid(b_pose, idx)
            a_uid = _pose_uid(a_pose, idx)
            state_changes, keypoint_shifts = _compare_pose_points(b_pose, a_pose)

            matched_pose_records.append({
                "image_uid": image_uid,
                "file_name": file_name,
                "before_uid": b_uid,
                "after_uid": a_uid,
                "seat": seat,
                "state_changes": state_changes,
                "keypoint_shifts": keypoint_shifts,
            })

            if state_changes:
                pose_diffs_count += 1
                changed_desc = ", ".join(
                    f"kp{sc['id']}:{sc['before_state']}->{sc['after_state']}"
                    for sc in state_changes[:6]
                )
                if len(state_changes) > 6:
                    changed_desc += f" (+{len(state_changes) - 6} more)"
                head_or_many = len(state_changes) >= 3 or any(
                    1 <= int(sc["id"]) <= 5 for sc in state_changes if isinstance(sc["id"], int)
                )
                disagreements.append(_make_disagreement(
                    image_uid=image_uid,
                    file_name=file_name,
                    kind="pose_state_change",
                    before_uid=b_uid,
                    after_uid=a_uid,
                    summary=f"Pose seat={seat} state changes ({len(state_changes)}): {changed_desc}",
                    priority="high" if head_or_many else "medium",
                ))

            if keypoint_shifts:
                pose_diffs_count += 1
                max_shift = max(item["distance_px"] for item in keypoint_shifts)
                has_visible = any(
                    item["before_state"] == "visible" or item["after_state"] == "visible"
                    for item in keypoint_shifts
                )
                shift_desc = ", ".join(
                    f"kp{ks['id']}:{ks['distance_px']:.1f}px" for ks in keypoint_shifts[:6]
                )
                if len(keypoint_shifts) > 6:
                    shift_desc += f" (+{len(keypoint_shifts) - 6} more)"
                priority = "medium" if (has_visible or max_shift > POSE_OCCLUDED_TOL_PX) else "low"
                disagreements.append(_make_disagreement(
                    image_uid=image_uid,
                    file_name=file_name,
                    kind="pose_keypoint_shift",
                    before_uid=b_uid,
                    after_uid=a_uid,
                    summary=f"Pose seat={seat} keypoint shifts > {POSE_SHIFT_PX_THRESHOLD:.1f}px (max={max_shift:.1f}px): {shift_desc}",
                    priority=priority,
                ))

        per_image_records.append({
            "image_uid": image_uid,
            "file_name": file_name,
            "matched_boxes": len(matched_b),
            "removed_boxes": len(removed_b),
            "added_boxes": len(added_b),
            "matched_poses": len(matched_p),
            "removed_poses": len(removed_p),
            "added_poses": len(added_p),
            "disagreement_count": len(disagreements) - img_disagreements_start,
        })

    disagreements.sort(
        key=lambda item: (
            PRIORITY_ORDER.get(item["priority"], 99),
            item["file_name"],
            item["image_uid"],
            item["kind"],
            item["before_uid"] or "",
            item["after_uid"] or "",
        )
    )

    total_disagreements = len(disagreements)
    summary = {
        "matched_boxes": matched_boxes_count,
        "added_boxes": added_boxes_count,
        "removed_boxes": removed_boxes_count,
        "class_changes": class_changes_count,
        "attr_changes": attr_changes_count,
        "bbox_shifts": bbox_shifts_count,
        "pose_diffs": pose_diffs_count,
        "total_disagreements": total_disagreements,
        "images_compared": len(all_image_uids),
        "matched_poses": matched_poses_count,
        "added_poses": added_poses_count,
        "removed_poses": removed_poses_count,
    }

    return {
        "provenance": {
            "before": before_payload.get("provenance") or {},
            "after": after_payload.get("provenance") or {},
            "min_iou": float(min_iou),
            "bbox_shift_iou_threshold": BBOX_SHIFT_IOU_THRESHOLD,
            "pose_shift_px_threshold": POSE_SHIFT_PX_THRESHOLD,
        },
        "summary": summary,
        "box_diffs": {
            "matched": matched_box_records,
            "added": added_box_records,
            "removed": removed_box_records,
        },
        "pose_diffs": {
            "matched": matched_pose_records,
            "added": added_pose_records,
            "removed": removed_pose_records,
        },
        "per_image": per_image_records,
        "disagreements": disagreements,
    }


def export_review_queue_csv(
    disagreements: list[dict],
    out_path: Path,
    *,
    reviewer: str = "",
    default_status: str = "open",
) -> Path:
    """Export disagreements in ``qc/review_log.csv`` schema (``image,issue,status,reason,reviewer``)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=["image", "issue", "status", "reason", "reviewer"],
        )
        writer.writeheader()
        for item in disagreements:
            uids = "/".join(u for u in (item.get("before_uid"), item.get("after_uid")) if u)
            prefix = f"[{item['priority'].upper()}][{item['kind']}]"
            uid_part = f" ({uids})" if uids else ""
            writer.writerow({
                "image": item["file_name"],
                "issue": f"{prefix}{uid_part} {item['summary']}",
                "status": default_status,
                "reason": "",
                "reviewer": reviewer,
            })
    return out_path


def _read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def load_snapshot(source: Path, manifest_path: Path | None = None) -> dict:
    """Load a snapshot from a normalized dir, JSON snapshot, or CVAT XML file/dir."""
    if source.is_dir() and (source / "images.jsonl").is_file():
        prov_file = source / "provenance.json"
        provenance = json.loads(prov_file.read_text(encoding="utf-8")) if prov_file.is_file() else {"source": str(source)}
        return {
            "images": _read_jsonl(source / "images.jsonl"),
            "boxes": _read_jsonl(source / "boxes.jsonl"),
            "poses": _read_jsonl(source / "poses.jsonl"),
            "provenance": provenance,
        }
    if source.is_file() and source.suffix.lower() == ".json":
        return json.loads(source.read_text(encoding="utf-8"))

    from oms_lab.normalize import load_manifest_by_name, normalize_xml

    manifest = load_manifest_by_name(manifest_path) if manifest_path else {}
    xmls = sorted(source.rglob("*.xml")) if source.is_dir() else [source]
    if not xmls:
        raise FileNotFoundError(f"No XML or normalized snapshot found in {source}")
    merged: dict[str, Any] = {"images": [], "boxes": [], "poses": [], "provenance": {"files": []}}
    seen_images: set[str] = set()
    for xml in xmls:
        payload = normalize_xml(xml, manifest)
        for row in payload["images"]:
            if row["file_name"] not in seen_images:
                seen_images.add(row["file_name"])
                merged["images"].append(row)
        merged["boxes"].extend(payload["boxes"])
        merged["poses"].extend(payload["poses"])
        merged["provenance"]["files"].append(payload["provenance"])
    return merged


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare before/after OMS & Pose snapshots")
    parser.add_argument("--before", required=True, help="Before XML, JSON, or normalized directory")
    parser.add_argument("--after", required=True, help="After XML, JSON, or normalized directory")
    parser.add_argument("--manifest", default="", help="Optional manifest jsonl for XML inputs")
    parser.add_argument("--min-iou", type=float, default=0.5, help="Minimum box IoU (default 0.5)")
    parser.add_argument("--out", default="", help="Optional output directory for compare_report.json & review_queue.csv")
    parser.add_argument("--reviewer", default="", help="Optional reviewer name for review_queue.csv")
    args = parser.parse_args(argv)

    manifest_path = Path(args.manifest) if args.manifest else None
    before_payload = load_snapshot(Path(args.before), manifest_path)
    after_payload = load_snapshot(Path(args.after), manifest_path)
    report = compare_snapshots(before_payload, after_payload, min_iou=args.min_iou)

    if args.out:
        out_dir = Path(args.out)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "compare_report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        export_review_queue_csv(
            report["disagreements"],
            out_dir / "review_queue.csv",
            reviewer=args.reviewer,
        )
    print(json.dumps(report["summary"], indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
