# @status: ACTIVE_SSOT
# @ttl: permanent
# @owner: agent-04
# @created: 2026-12-08
# @expires: never
"""Pure-Python geometry inspection rules for Day 22 OMS Harness."""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Sequence

_VALID_PRIORITIES = {
    "ERROR": 1,
    "REVIEW": 2,
    "INFO": 4,
}


def _parse_box(bbox: Any) -> tuple[float, float, float, float] | None:
    """Return (x1, y1, x2, y2) as finite floats with x2 > x1 and y2 > y1, else None."""
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return None
    coords: list[float] = []
    for val in bbox:
        if isinstance(val, bool):
            return None
        try:
            fval = float(val)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(fval):
            return None
        coords.append(fval)
    x1, y1, x2, y2 = coords
    if x2 <= x1 or y2 <= y1:
        return None
    return x1, y1, x2, y2


def short_side(bbox: Sequence[float]) -> float:
    """Return min(width, height) of a valid bbox, or 0.0 if invalid."""
    parsed = _parse_box(bbox)
    if parsed is None:
        return 0.0
    x1, y1, x2, y2 = parsed
    return min(x2 - x1, y2 - y1)


def box_area(bbox: Sequence[float]) -> float:
    """Return area (width * height) of a valid bbox, or 0.0 if invalid."""
    parsed = _parse_box(bbox)
    if parsed is None:
        return 0.0
    x1, y1, x2, y2 = parsed
    return (x2 - x1) * (y2 - y1)


def compute_iou(box_a: Sequence[float], box_b: Sequence[float]) -> float:
    """Compute Intersection over Union for two [x1, y1, x2, y2] boxes."""
    parsed_a = _parse_box(box_a)
    parsed_b = _parse_box(box_b)
    if parsed_a is None or parsed_b is None:
        return 0.0

    ax1, ay1, ax2, ay2 = parsed_a
    bx1, by1, bx2, by2 = parsed_b

    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)

    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0

    area_a = (ax2 - ax1) * (ay2 - ay1)
    area_b = (bx2 - bx1) * (by2 - by1)
    union = area_a + area_b - inter
    if union <= 0.0:
        return 0.0
    return inter / union


def _make_finding(
    *,
    rule_id: str,
    severity: str,
    priority: int,
    image_uid: str,
    file_name: str,
    annotation_uids: list[str],
    seat: str,
    description: str,
    details: dict[str, Any],
) -> dict[str, Any]:
    return {
        "rule_id": rule_id,
        "severity": severity,
        "category": "geometry",
        "image_uid": image_uid,
        "file_name": file_name,
        "annotation_uids": annotation_uids,
        "seat": seat,
        "description": description,
        "priority": priority,
        "details": details,
    }


def _image_dims(image: dict[str, Any] | None) -> tuple[float, float] | None:
    if not image:
        return None
    try:
        w = float(image["width"])
        h = float(image["height"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (math.isfinite(w) and math.isfinite(h)) or w <= 0.0 or h <= 0.0:
        return None
    return w, h


def inspect_geometry(
    boxes: list[dict[str, Any]],
    images: dict[str, dict[str, Any]],
    thresholds: dict[str, Any],
) -> list[dict[str, Any]]:
    """Run all 8 geometry inspection rules without mutating inputs."""
    cfg = thresholds or {}
    item_min_px = float(cfg.get("item_min_short_side_px", 20))
    bounds_tol = 1.0
    edge_margin = 2.0
    same_class_iou_bar = 0.70
    cross_class_iou_bar = 0.85
    oversized_area_ratio_bar = 0.85
    non_item_min_px = 20.0

    findings: list[dict[str, Any]] = []
    valid_boxes_by_image: dict[str, list[tuple[dict[str, Any], tuple[float, float, float, float]]]] = defaultdict(list)

    for box in boxes:
        image_uid = str(box.get("image_uid") or "")
        image = images.get(image_uid)
        file_name = str((image or {}).get("file_name") or "")
        uid = str(box.get("annotation_uid") or "")
        seat = str(box.get("seat") or "")
        label = str(box.get("label") or "")
        raw_bbox = box.get("bbox")

        parsed = _parse_box(raw_bbox)
        if parsed is None:
            findings.append(
                _make_finding(
                    rule_id="E_BBOX_NONFINITE",
                    severity="ERROR",
                    priority=1,
                    image_uid=image_uid,
                    file_name=file_name,
                    annotation_uids=[uid],
                    seat=seat,
                    description=f"Invalid or non-finite bbox {raw_bbox!r} on {label or 'box'}",
                    details={"bbox": list(raw_bbox) if isinstance(raw_bbox, (list, tuple)) else raw_bbox},
                )
            )
            continue

        x1, y1, x2, y2 = parsed
        valid_boxes_by_image[image_uid].append((box, parsed))

        dims = _image_dims(image)
        out_of_bounds = False
        if dims is not None:
            width, height = dims
            if x1 < -bounds_tol or y1 < -bounds_tol or x2 > width + bounds_tol or y2 > height + bounds_tol:
                out_of_bounds = True
                findings.append(
                    _make_finding(
                        rule_id="E_BBOX_OUT_OF_BOUNDS",
                        severity="ERROR",
                        priority=1,
                        image_uid=image_uid,
                        file_name=file_name,
                        annotation_uids=[uid],
                        seat=seat,
                        description=(
                            f"Bbox {[x1, y1, x2, y2]} exceeds image bounds {width}x{height} "
                            f"beyond {bounds_tol:.1f}px tolerance"
                        ),
                        details={
                            "bbox": [x1, y1, x2, y2],
                            "image_width": width,
                            "image_height": height,
                            "tolerance_px": bounds_tol,
                        },
                    )
                )

            if not out_of_bounds:
                img_area = width * height
                area = (x2 - x1) * (y2 - y1)
                area_ratio = area / img_area
                if area_ratio > oversized_area_ratio_bar:
                    findings.append(
                        _make_finding(
                            rule_id="H_OVERSIZED_BOX",
                            severity="REVIEW",
                            priority=3,
                            image_uid=image_uid,
                            file_name=file_name,
                            annotation_uids=[uid],
                            seat=seat,
                            description=(
                                f"Box covers {area_ratio * 100:.1f}% of image area "
                                f"(>{oversized_area_ratio_bar * 100:.0f}%)"
                            ),
                            details={
                                "box_area": round(area, 4),
                                "image_area": round(img_area, 4),
                                "area_ratio": round(area_ratio, 6),
                                "threshold": oversized_area_ratio_bar,
                            },
                        )
                    )

                touched_edges: list[str] = []
                if x1 <= edge_margin:
                    touched_edges.append("left")
                if y1 <= edge_margin:
                    touched_edges.append("top")
                if width - x2 <= edge_margin:
                    touched_edges.append("right")
                if height - y2 <= edge_margin:
                    touched_edges.append("bottom")

                if touched_edges and box.get("occluded") is False:
                    findings.append(
                        _make_finding(
                            rule_id="H_EDGE_TRUNC_UNFLAGGED",
                            severity="REVIEW",
                            priority=3,
                            image_uid=image_uid,
                            file_name=file_name,
                            annotation_uids=[uid],
                            seat=seat,
                            description=(
                                f"Box touches image border ({', '.join(touched_edges)} <= {edge_margin:.0f}px) "
                                "with occluded=False"
                            ),
                            details={
                                "edges": touched_edges,
                                "edge_margin_px": edge_margin,
                                "occluded": False,
                            },
                        )
                    )

        ss = min(x2 - x1, y2 - y1)
        if label == "item" and ss < item_min_px:
            findings.append(
                _make_finding(
                    rule_id="R_SMALL_ITEM",
                    severity="REVIEW",
                    priority=3,
                    image_uid=image_uid,
                    file_name=file_name,
                    annotation_uids=[uid],
                    seat=seat,
                    description=f"Item short_side {ss:.2f}px < {item_min_px:.2f}px",
                    details={
                        "short_side_px": round(ss, 4),
                        "min_short_side_px": item_min_px,
                    },
                )
            )
        elif label in {"person", "child_seat"} and ss < non_item_min_px:
            findings.append(
                _make_finding(
                    rule_id="H_TINY_NON_ITEM",
                    severity="REVIEW",
                    priority=2,
                    image_uid=image_uid,
                    file_name=file_name,
                    annotation_uids=[uid],
                    seat=seat,
                    description=(
                        f"{label} short_side {ss:.2f}px < {non_item_min_px:.0f}px "
                        "(below IoU scoring bar, needs visual check)"
                    ),
                    details={
                        "label": label,
                        "short_side_px": round(ss, 4),
                        "min_short_side_px": non_item_min_px,
                    },
                )
            )

    # Pairwise duplicate-box checks within each image
    for image_uid, group in valid_boxes_by_image.items():
        if len(group) < 2:
            continue
        image = images.get(image_uid)
        file_name = str((image or {}).get("file_name") or "")

        for i in range(len(group)):
            box_a, parsed_a = group[i]
            uid_a = str(box_a.get("annotation_uid") or "")
            label_a = str(box_a.get("label") or "")
            seat_a = str(box_a.get("seat") or "")

            for j in range(i + 1, len(group)):
                box_b, parsed_b = group[j]
                uid_b = str(box_b.get("annotation_uid") or "")
                label_b = str(box_b.get("label") or "")
                seat_b = str(box_b.get("seat") or "")

                iou_val = compute_iou(parsed_a, parsed_b)
                pair_seat = seat_a if seat_a == seat_b else (seat_a or seat_b or "")

                if label_a == label_b:
                    if iou_val >= same_class_iou_bar:
                        findings.append(
                            _make_finding(
                                rule_id="H_DUP_BOX_SAME_CLASS",
                                severity="REVIEW",
                                priority=2,
                                image_uid=image_uid,
                                file_name=file_name,
                                annotation_uids=[uid_a, uid_b],
                                seat=pair_seat,
                                description=(
                                    f"Same-class overlap ({label_a}) IoU={iou_val:.3f} >= {same_class_iou_bar:.2f} "
                                    "(possible duplicate box)"
                                ),
                                details={
                                    "label": label_a,
                                    "iou": round(iou_val, 6),
                                    "threshold": same_class_iou_bar,
                                },
                            )
                        )
                else:
                    if {label_a, label_b} == {"person", "child_seat"}:
                        continue
                    if iou_val >= cross_class_iou_bar:
                        findings.append(
                            _make_finding(
                                rule_id="H_DUP_BOX_CROSS_CLASS",
                                severity="REVIEW",
                                priority=2,
                                image_uid=image_uid,
                                file_name=file_name,
                                annotation_uids=[uid_a, uid_b],
                                seat=pair_seat,
                                description=(
                                    f"Cross-class overlap ({label_a} vs {label_b}) IoU={iou_val:.3f} >= "
                                    f"{cross_class_iou_bar:.2f} (possible duplicate box)"
                                ),
                                details={
                                    "labels": [label_a, label_b],
                                    "iou": round(iou_val, 6),
                                    "threshold": cross_class_iou_bar,
                                },
                            )
                        )

    return findings
