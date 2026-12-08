# @status: ACTIVE_SSOT
# @ttl: permanent
# @owner: agent-07
# @created: 2026-12-08
# @expires: never
"""Pose 17 scope classification, structural/heuristic QC inspection, and summary."""

from __future__ import annotations

import math
from collections import Counter, defaultdict

HEAD_IDS: tuple[int, ...] = (1, 2, 3, 4, 5)
DEFAULT_POSE_IDS: tuple[int, ...] = tuple(range(1, 18))
DEFAULT_POSE_STATES: tuple[str, ...] = ("visible", "occluded", "outside")
PAIRED_JOINTS: tuple[tuple[int, int], ...] = (
    (2, 3),
    (4, 5),
    (6, 7),
    (8, 9),
    (10, 11),
    (12, 13),
    (14, 15),
    (16, 17),
)
FAKE_ORIGIN_RADIUS_PX = 1.5
SIDE_SWAP_TOL_PX = 15.0
BOX_MARGIN_PX = 15.0
OUTSIDE_BOX_MAX_RATIO = 0.30


def _finding(
    rule_id: str,
    severity: str,
    image_uid: str,
    file_name: str,
    annotation_uids: list[str],
    seat: str | None,
    description: str,
    priority: int,
    details: dict | None = None,
) -> dict:
    return {
        "rule_id": rule_id,
        "severity": severity,
        "category": "pose",
        "image_uid": image_uid,
        "file_name": file_name,
        "annotation_uids": annotation_uids,
        "seat": seat,
        "description": description,
        "priority": priority,
        "details": details or {},
    }


def _parse_xy(pt: dict) -> tuple[float, float] | None:
    x, y = pt.get("x"), pt.get("y")
    if x is None or y is None or isinstance(x, bool) or isinstance(y, bool):
        return None
    try:
        fx, fy = float(x), float(y)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(fx) and math.isfinite(fy)):
        return None
    return fx, fy


def _valid_bbox(bbox) -> tuple[float, float, float, float] | None:
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return None
    try:
        x1, y1, x2, y2 = (float(v) for v in bbox)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (x1, y1, x2, y2)):
        return None
    if x2 <= x1 or y2 <= y1:
        return None
    return x1, y1, x2, y2


def classify_pose_scope(points: list[dict], min_visible: int = 6) -> str:
    """Classify a Pose 17 point list into IN_SCOPE, UNCERTAIN_SCOPE, or OUT_OF_SCOPE."""
    pts = [pt for pt in (points or []) if isinstance(pt, dict)]
    head_ok = any(
        pt.get("id") in HEAD_IDS and pt.get("state") in {"visible", "occluded"}
        for pt in pts
    )
    visible_count = sum(1 for pt in pts if pt.get("state") == "visible")
    if head_ok and visible_count >= min_visible:
        return "IN_SCOPE"
    if head_ok and visible_count < min_visible:
        return "UNCERTAIN_SCOPE"
    return "OUT_OF_SCOPE"


def inspect_poses(
    poses: list[dict],
    boxes: list[dict],
    images: dict[str, dict],
    seat_map: dict,
    pose_schema: dict,
) -> list[dict]:
    """Run Pose 17 schema, geometry, seat-link, scope, and heuristic checks."""
    findings: list[dict] = []

    expected_label = (pose_schema or {}).get("label") or "person"
    schema_points = (pose_schema or {}).get("points")
    if schema_points:
        expected_ids = sorted(
            pt["id"] for pt in schema_points if isinstance(pt, dict) and "id" in pt
        )
    else:
        expected_ids = list(DEFAULT_POSE_IDS)
    valid_states = set((pose_schema or {}).get("states") or DEFAULT_POSE_STATES)

    seats_cfg = (seat_map or {}).get("seats") or {}
    observable_seats = {
        seat for seat, status in seats_cfg.items() if status == "observable"
    }

    boxes_by_image: dict[str, list[dict]] = defaultdict(list)
    for box in boxes or []:
        if isinstance(box, dict):
            boxes_by_image[box.get("image_uid", "")].append(box)

    for pose in poses or []:
        image_uid = pose.get("image_uid", "")
        ann_uid = pose.get("annotation_uid")
        uids = [ann_uid] if ann_uid else []
        image_info = (images or {}).get(image_uid) or {}
        file_name = image_info.get("file_name", "")
        seat = pose.get("seat")

        # 1. E_POSE_LABEL
        label = pose.get("label")
        if label != expected_label:
            findings.append(
                _finding(
                    "E_POSE_LABEL",
                    "ERROR",
                    image_uid,
                    file_name,
                    uids,
                    seat,
                    f"skeleton label {label!r} != {expected_label!r}",
                    priority=1,
                    details={"label": label, "expected": expected_label},
                )
            )

        # 2. E_POSE_IDS
        raw_points = pose.get("points")
        points = [pt for pt in raw_points if isinstance(pt, dict)] if isinstance(raw_points, list) else []
        ids = [pt.get("id") for pt in points]
        int_ids = [i for i in ids if isinstance(i, int) and not isinstance(i, bool)]
        if (
            not isinstance(raw_points, list)
            or len(ids) != len(expected_ids)
            or len(set(int_ids)) != len(expected_ids)
            or sorted(int_ids) != expected_ids
        ):
            findings.append(
                _finding(
                    "E_POSE_IDS",
                    "ERROR",
                    image_uid,
                    file_name,
                    uids,
                    seat,
                    f"point IDs {ids!r} are not 1..17 once each",
                    priority=1,
                    details={"ids": ids, "expected_ids": expected_ids},
                )
            )

        width = image_info.get("width")
        height = image_info.get("height")
        has_dims = (
            isinstance(width, (int, float))
            and isinstance(height, (int, float))
            and not isinstance(width, bool)
            and not isinstance(height, bool)
            and width > 0
            and height > 0
        )

        by_id: dict[int, dict] = {}
        visible_coords: list[tuple[int, float, float]] = []

        for pt in points:
            pid = pt.get("id")
            if isinstance(pid, int) and not isinstance(pid, bool) and pid not in by_id:
                by_id[pid] = pt

            state = pt.get("state")
            if state not in valid_states:
                findings.append(
                    _finding(
                        "E_POSE_IDS",
                        "ERROR",
                        image_uid,
                        file_name,
                        uids,
                        seat,
                        f"point {pid!r} has invalid state {state!r}",
                        priority=1,
                        details={"point_id": pid, "state": state, "valid_states": sorted(valid_states)},
                    )
                )
                continue

            if state == "outside":
                continue

            # 3. E_POSE_GEOM
            xy = _parse_xy(pt)
            if xy is None:
                findings.append(
                    _finding(
                        "E_POSE_GEOM",
                        "ERROR",
                        image_uid,
                        file_name,
                        uids,
                        seat,
                        f"non-outside point {pid!r} missing or invalid coordinates",
                        priority=1,
                        details={"point_id": pid, "state": state, "x": pt.get("x"), "y": pt.get("y")},
                    )
                )
                continue

            fx, fy = xy
            if has_dims and not (0.0 <= fx <= float(width) and 0.0 <= fy <= float(height)):
                findings.append(
                    _finding(
                        "E_POSE_GEOM",
                        "ERROR",
                        image_uid,
                        file_name,
                        uids,
                        seat,
                        f"point {pid!r} ({fx:.1f}, {fy:.1f}) outside image bounds [0, {width}] x [0, {height}]",
                        priority=1,
                        details={"point_id": pid, "state": state, "x": fx, "y": fy, "width": width, "height": height},
                    )
                )

            if state == "visible":
                visible_coords.append((pid, fx, fy))

            # 8. H_POSE_FAKE_ORIGIN
            if math.hypot(fx, fy) <= FAKE_ORIGIN_RADIUS_PX:
                findings.append(
                    _finding(
                        "H_POSE_FAKE_ORIGIN",
                        "REVIEW",
                        image_uid,
                        file_name,
                        uids,
                        seat,
                        f"point {pid!r} ({state}) placed near origin ({fx:.2f}, {fy:.2f}); likely meant outside=1",
                        priority=2,
                        details={"point_id": pid, "state": state, "x": fx, "y": fy, "radius_px": FAKE_ORIGIN_RADIUS_PX},
                    )
                )

        # 4. E_POSE_SEAT
        if not seat or seat not in observable_seats:
            desc = (
                "skeleton missing seat attribute"
                if not seat
                else f"skeleton seat {seat!r} is not observable in seat_map"
            )
            findings.append(
                _finding(
                    "E_POSE_SEAT",
                    "ERROR",
                    image_uid,
                    file_name,
                    uids,
                    seat,
                    desc,
                    priority=1,
                    details={"seat": seat, "observable_seats": sorted(observable_seats)},
                )
            )

        # 5. E_POSE_NO_PERSON_BOX
        img_boxes = boxes_by_image.get(image_uid, [])
        matching_person_boxes = (
            [
                box
                for box in img_boxes
                if box.get("label") == "person" and box.get("seat") == seat
            ]
            if seat
            else []
        )
        if img_boxes and not matching_person_boxes:
            findings.append(
                _finding(
                    "E_POSE_NO_PERSON_BOX",
                    "ERROR",
                    image_uid,
                    file_name,
                    uids,
                    seat,
                    f"no person box matches ({image_uid}, {seat})",
                    priority=1,
                    details={"seat": seat, "n_image_boxes": len(img_boxes)},
                )
            )

        # 6. R_SCOPE & 7. R_POSE_OUT_OF_SCOPE
        scope = classify_pose_scope(points)
        visible_count = sum(1 for pt in points if pt.get("state") == "visible")
        head_present = any(
            pt.get("id") in HEAD_IDS and pt.get("state") in {"visible", "occluded"}
            for pt in points
        )
        if scope == "UNCERTAIN_SCOPE":
            findings.append(
                _finding(
                    "R_SCOPE",
                    "REVIEW",
                    image_uid,
                    file_name,
                    uids,
                    seat,
                    f"pose scope is UNCERTAIN_SCOPE (head evidence present, {visible_count}/17 visible < 6)",
                    priority=2,
                    details={"scope": scope, "visible_count": visible_count, "head_present": head_present},
                )
            )
        elif scope == "OUT_OF_SCOPE":
            findings.append(
                _finding(
                    "R_POSE_OUT_OF_SCOPE",
                    "REVIEW",
                    image_uid,
                    file_name,
                    uids,
                    seat,
                    f"pose scope is OUT_OF_SCOPE (head_present={head_present}, visible={visible_count}/17)",
                    priority=2,
                    details={"scope": scope, "visible_count": visible_count, "head_present": head_present},
                )
            )

        # 9. H_POSE_SIDE_SWAP
        for right_id, left_id in PAIRED_JOINTS:
            right_pt = by_id.get(right_id)
            left_pt = by_id.get(left_id)
            if not right_pt or not left_pt:
                continue
            if right_pt.get("state") != "visible" or left_pt.get("state") != "visible":
                continue
            right_xy = _parse_xy(right_pt)
            left_xy = _parse_xy(left_pt)
            if right_xy is None or left_xy is None:
                continue
            rx, _ = right_xy
            lx, _ = left_xy
            if rx < lx - SIDE_SWAP_TOL_PX:
                findings.append(
                    _finding(
                        "H_POSE_SIDE_SWAP",
                        "REVIEW",
                        image_uid,
                        file_name,
                        uids,
                        seat,
                        f"paired joints ({right_id}, {left_id}) may be side-swapped or crossed (right_x={rx:.1f} < left_x={lx:.1f} - {SIDE_SWAP_TOL_PX:.1f})",
                        priority=3,
                        details={
                            "pair": [right_id, left_id],
                            "image_right_id": right_id,
                            "image_left_id": left_id,
                            "right_x": rx,
                            "left_x": lx,
                            "delta_x": round(rx - lx, 2),
                        },
                    )
                )

        # 10. H_POSE_OUTSIDE_PERSON_BOX
        if matching_person_boxes and visible_coords:
            valid_candidates = []
            for box in matching_person_boxes:
                parsed_box = _valid_bbox(box.get("bbox"))
                if parsed_box is None:
                    continue
                x1, y1, x2, y2 = parsed_box
                outside_ids = [
                    pid
                    for pid, fx, fy in visible_coords
                    if not (
                        x1 - BOX_MARGIN_PX <= fx <= x2 + BOX_MARGIN_PX
                        and y1 - BOX_MARGIN_PX <= fy <= y2 + BOX_MARGIN_PX
                    )
                ]
                valid_candidates.append((len(outside_ids), outside_ids, box))

            if valid_candidates:
                n_outside, outside_ids, best_box = min(valid_candidates, key=lambda item: item[0])
                outside_ratio = n_outside / len(visible_coords)
                if outside_ratio > OUTSIDE_BOX_MAX_RATIO:
                    findings.append(
                        _finding(
                            "H_POSE_OUTSIDE_PERSON_BOX",
                            "REVIEW",
                            image_uid,
                            file_name,
                            uids,
                            seat,
                            f"{n_outside}/{len(visible_coords)} ({outside_ratio:.0%}) visible keypoints fall outside matching person box (+{BOX_MARGIN_PX:.0f}px margin)",
                            priority=3,
                            details={
                                "outside_count": n_outside,
                                "visible_count": len(visible_coords),
                                "outside_ratio": round(outside_ratio, 4),
                                "outside_point_ids": outside_ids,
                                "margin_px": BOX_MARGIN_PX,
                                "box_annotation_uid": best_box.get("annotation_uid"),
                                "bbox": best_box.get("bbox"),
                            },
                        )
                    )

    return findings


def summarize_poses(poses: list[dict]) -> dict:
    """Compute aggregate statistics over Pose 17 records."""
    pose_list = list(poses or [])
    scope_counts = Counter({"IN_SCOPE": 0, "UNCERTAIN_SCOPE": 0, "OUT_OF_SCOPE": 0})
    seat_counts: Counter[str] = Counter()
    state_counts = Counter({"visible": 0, "occluded": 0, "outside": 0, "invalid": 0})
    images_seen: set[str] = set()
    total_visible = 0

    for pose in pose_list:
        if not isinstance(pose, dict):
            continue
        image_uid = pose.get("image_uid")
        if image_uid:
            images_seen.add(image_uid)

        seat = pose.get("seat") or "missing"
        seat_counts[seat] += 1

        raw_points = pose.get("points")
        points = [pt for pt in raw_points if isinstance(pt, dict)] if isinstance(raw_points, list) else []
        scope = classify_pose_scope(points)
        scope_counts[scope] += 1

        for pt in points:
            state = pt.get("state")
            if state in {"visible", "occluded", "outside"}:
                state_counts[state] += 1
                if state == "visible":
                    total_visible += 1
            else:
                state_counts["invalid"] += 1

    total_poses = len(pose_list)
    return {
        "total_poses": total_poses,
        "n_images": len(images_seen),
        "scope_counts": dict(scope_counts),
        "seat_counts": dict(sorted(seat_counts.items())),
        "state_counts": dict(state_counts),
        "total_keypoints": sum(state_counts.values()),
        "avg_visible_per_pose": round(total_visible / total_poses, 2) if total_poses else 0.0,
    }
