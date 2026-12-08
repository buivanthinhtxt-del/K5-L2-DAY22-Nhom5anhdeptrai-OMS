# @status: ACTIVE_SSOT
# @ttl: permanent
# @owner: agent-05
# @created: 2026-12-08
# @expires: never
"""Seat-map validation and seat occupancy distribution checks for OMS Day 22."""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

OCCUPANT_LABELS = frozenset({"person", "child_seat"})
LAYOUT_CHECKED_LABELS = frozenset({"person", "child_seat", "item"})
VALID_OCCUPANT_SEATS = frozenset({"S1", "S2", "S3", "S4", "S5"})

PRIORITY_BY_SEVERITY = {
    "ERROR": 1,
    "INFO": 4,
}


def _finite_bbox(bbox: Any) -> tuple[float, float, float, float] | None:
    """Return (x1, y1, x2, y2) if bbox is finite and strictly ordered, else None."""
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
    return (x1, y1, x2, y2)


def _positive_width(image: dict[str, Any]) -> float | None:
    """Return image width as positive finite float, or None if unavailable."""
    raw_width = image.get("width")
    if raw_width is None:
        return None
    try:
        width = float(raw_width)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(width) or width <= 0.0:
        return None
    return width


def _is_present_seat(seat: Any, seats_cfg: dict[str, str]) -> bool:
    """Return True if seat is a valid seat that is not marked not_present."""
    if not isinstance(seat, str) or not seat:
        return False
    if seats_cfg:
        return seat in seats_cfg and seats_cfg[seat] != "not_present"
    return seat in VALID_OCCUPANT_SEATS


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
        "category": "seat",
        "image_uid": image_uid,
        "file_name": file_name,
        "annotation_uids": list(annotation_uids),
        "seat": seat,
        "description": description,
        "priority": priority,
        "details": dict(details),
    }


def inspect_seats(
    boxes: list[dict[str, Any]],
    images: dict[str, dict[str, Any]],
    seat_map: dict[str, Any],
) -> list[dict[str, Any]]:
    """Inspect seat assignments, seat-map layout, band alignment, and co-occupancy.

    Rules implemented:
    1. E_SEAT_LAYOUT (ERROR, prio 1): person/child_seat/item on a not_present seat.
    2. R_DUP_SEAT (REVIEW, prio 2): >=2 person boxes on same seat in same image.
    3. H_SEAT_BAND_MISMATCH (REVIEW, prio 3): person/child_seat center_x outside
       expanded x-band on an observable seat (advisory only; hip contact governs seat).
    4. R_CHILD_DRIVER (REVIEW, prio 2): person with age=='child' and seat=='S1'.
    5. I_EMPTY_CHILD_SEAT (INFO, prio 4): child_seat on a seat with no person.
    6. I_PERSON_IN_CHILD_SEAT (INFO, prio 4): child_seat and person co-occupying same seat.
    """
    findings: list[dict[str, Any]] = []
    seats_cfg: dict[str, str] = seat_map.get("seats") or {}
    bands_cfg: dict[str, list[float] | tuple[float, float]] = seat_map.get("bands_x_fraction") or {}
    try:
        half_width = float(seat_map.get("ambiguous_band_half_width", 0.0) or 0.0)
    except (TypeError, ValueError):
        half_width = 0.0
    seat_map_id = str(seat_map.get("id") or "")

    persons_by_seat: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    child_seats_by_seat: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)

    for box in boxes:
        label = box.get("label")
        image_uid = str(box.get("image_uid") or "")
        ann_uid = str(box.get("annotation_uid") or "")
        image = images.get(image_uid) or {}
        file_name = str(image.get("file_name") or "")
        seat = box.get("seat")
        seat_str = str(seat) if isinstance(seat, str) else ""

        # Rule 1: E_SEAT_LAYOUT
        if label in LAYOUT_CHECKED_LABELS and seat_str in seats_cfg and seats_cfg[seat_str] == "not_present":
            findings.append(
                _make_finding(
                    rule_id="E_SEAT_LAYOUT",
                    severity="ERROR",
                    priority=1,
                    image_uid=image_uid,
                    file_name=file_name,
                    annotation_uids=[ann_uid] if ann_uid else [],
                    seat=seat_str,
                    description=(
                        f"{label} assigned to seat {seat_str!r}, which is 'not_present' "
                        f"in seat map {seat_map_id or 'unknown'}."
                    ),
                    details={
                        "label": label,
                        "seat_status": "not_present",
                        "seat_map_id": seat_map_id,
                    },
                )
            )

        # Rule 4: R_CHILD_DRIVER
        if label == "person" and box.get("age") == "child" and seat_str == "S1":
            findings.append(
                _make_finding(
                    rule_id="R_CHILD_DRIVER",
                    severity="REVIEW",
                    priority=2,
                    image_uid=image_uid,
                    file_name=file_name,
                    annotation_uids=[ann_uid] if ann_uid else [],
                    seat="S1",
                    description="Person with age='child' assigned to driver seat S1.",
                    details={
                        "age": "child",
                        "seat_status": seats_cfg.get("S1", "unknown"),
                    },
                )
            )

        # Rule 3: H_SEAT_BAND_MISMATCH (advisory REVIEW only, NEVER ERROR)
        if (
            label in OCCUPANT_LABELS
            and seat_str
            and seats_cfg.get(seat_str) == "observable"
            and seat_str in bands_cfg
        ):
            coords = _finite_bbox(box.get("bbox"))
            width = _positive_width(image)
            band = bands_cfg[seat_str]
            if coords is not None and width is not None and isinstance(band, (list, tuple)) and len(band) == 2:
                x1, _y1, x2, _y2 = coords
                lo, hi = float(band[0]), float(band[1])
                expanded_lo = lo - half_width
                expanded_hi = hi + half_width
                center_x_norm = ((x1 + x2) * 0.5) / width
                if center_x_norm < expanded_lo or center_x_norm > expanded_hi:
                    findings.append(
                        _make_finding(
                            rule_id="H_SEAT_BAND_MISMATCH",
                            severity="REVIEW",
                            priority=3,
                            image_uid=image_uid,
                            file_name=file_name,
                            annotation_uids=[ann_uid] if ann_uid else [],
                            seat=seat_str,
                            description=(
                                f"{label} box center_x_norm={center_x_norm:.3f} falls outside "
                                f"expanded band [{expanded_lo:.3f}, {expanded_hi:.3f}] for {seat_str}; "
                                "advisory only because hip contact governs seat assignment."
                            ),
                            details={
                                "label": label,
                                "center_x_norm": round(center_x_norm, 6),
                                "band": [lo, hi],
                                "ambiguous_band_half_width": half_width,
                                "expanded_band": [round(expanded_lo, 6), round(expanded_hi, 6)],
                            },
                        )
                    )

        # Collect occupants on valid present seats for cross-box rules 2, 5, 6
        if _is_present_seat(seat_str, seats_cfg):
            key = (image_uid, seat_str)
            if label == "person":
                persons_by_seat[key].append(box)
            elif label == "child_seat":
                child_seats_by_seat[key].append(box)

    # Rule 2: R_DUP_SEAT
    for (image_uid, seat_str), group in persons_by_seat.items():
        if len(group) < 2:
            continue
        image = images.get(image_uid) or {}
        file_name = str(image.get("file_name") or "")
        ages = [b.get("age") for b in group]
        adult_holding_child_candidate = (
            len(group) == 2 and ages.count("adult") == 1 and ages.count("child") == 1
        )
        uids = [str(b.get("annotation_uid") or "") for b in group if b.get("annotation_uid")]
        desc = (
            f"{len(group)} person boxes on seat {seat_str}"
            + (" (adult-holding-child candidate; valid exception per guideline, never auto-delete)."
               if adult_holding_child_candidate
               else "; verify hip placement and seat assignment.")
        )
        findings.append(
            _make_finding(
                rule_id="R_DUP_SEAT",
                severity="REVIEW",
                priority=2,
                image_uid=image_uid,
                file_name=file_name,
                annotation_uids=uids,
                seat=seat_str,
                description=desc,
                details={
                    "count": len(group),
                    "ages": ages,
                    "adult_holding_child_candidate": adult_holding_child_candidate,
                },
            )
        )

    # Rules 5 & 6: I_EMPTY_CHILD_SEAT and I_PERSON_IN_CHILD_SEAT
    for (image_uid, seat_str), cs_group in child_seats_by_seat.items():
        image = images.get(image_uid) or {}
        file_name = str(image.get("file_name") or "")
        cs_uids = [str(b.get("annotation_uid") or "") for b in cs_group if b.get("annotation_uid")]
        person_group = persons_by_seat.get((image_uid, seat_str), [])
        if not person_group:
            findings.append(
                _make_finding(
                    rule_id="I_EMPTY_CHILD_SEAT",
                    severity="INFO",
                    priority=4,
                    image_uid=image_uid,
                    file_name=file_name,
                    annotation_uids=cs_uids,
                    seat=seat_str,
                    description=f"Empty child_seat on seat {seat_str} (no person on same seat).",
                    details={
                        "child_seat_count": len(cs_group),
                        "person_count": 0,
                    },
                )
            )
        else:
            person_uids = [str(b.get("annotation_uid") or "") for b in person_group if b.get("annotation_uid")]
            person_ages = [b.get("age") for b in person_group]
            findings.append(
                _make_finding(
                    rule_id="I_PERSON_IN_CHILD_SEAT",
                    severity="INFO",
                    priority=4,
                    image_uid=image_uid,
                    file_name=file_name,
                    annotation_uids=cs_uids + person_uids,
                    seat=seat_str,
                    description=(
                        f"child_seat and person co-occupying seat {seat_str} "
                        "(normal co-occupancy per guideline)."
                    ),
                    details={
                        "child_seat_uids": cs_uids,
                        "person_uids": person_uids,
                        "person_ages": person_ages,
                    },
                )
            )

    findings.sort(
        key=lambda f: (
            f["priority"],
            f["image_uid"],
            f["seat"],
            f["rule_id"],
            tuple(f["annotation_uids"]),
        )
    )
    return findings


def summarize_seat_distribution(boxes: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize box counts across seats, labels, ages, and seat co-occupancy patterns."""
    by_seat: dict[str, int] = defaultdict(int)
    by_label_and_seat: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    person_by_seat: dict[str, int] = defaultdict(int)
    person_age_by_seat: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    child_seat_by_seat: dict[str, int] = defaultdict(int)
    item_by_seat: dict[str, int] = defaultdict(int)

    image_uids: set[str] = set()
    persons_per_image_seat: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    child_seats_per_image_seat: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)

    for box in boxes:
        image_uid = str(box.get("image_uid") or "")
        if image_uid:
            image_uids.add(image_uid)
        label = str(box.get("label") or "<missing>")
        raw_seat = box.get("seat")
        seat_key = str(raw_seat) if isinstance(raw_seat, str) and raw_seat else "<missing>"

        by_seat[seat_key] += 1
        by_label_and_seat[label][seat_key] += 1

        if label == "person":
            person_by_seat[seat_key] += 1
            age = str(box.get("age") or "<missing>")
            person_age_by_seat[seat_key][age] += 1
            if isinstance(raw_seat, str) and raw_seat:
                persons_per_image_seat[(image_uid, raw_seat)].append(box)
        elif label == "child_seat":
            child_seat_by_seat[seat_key] += 1
            if isinstance(raw_seat, str) and raw_seat:
                child_seats_per_image_seat[(image_uid, raw_seat)].append(box)
        elif label == "item":
            item_by_seat[seat_key] += 1

    empty_child_seats = 0
    person_in_child_seat = 0
    for key, cs_list in child_seats_per_image_seat.items():
        if not cs_list:
            continue
        if persons_per_image_seat.get(key):
            person_in_child_seat += 1
        else:
            empty_child_seats += 1

    duplicate_person_seats = 0
    adult_holding_child_candidates = 0
    for p_list in persons_per_image_seat.values():
        if len(p_list) >= 2:
            duplicate_person_seats += 1
            ages = [b.get("age") for b in p_list]
            if len(p_list) == 2 and ages.count("adult") == 1 and ages.count("child") == 1:
                adult_holding_child_candidates += 1

    return {
        "total_boxes": len(boxes),
        "unique_images": len(image_uids),
        "by_seat": dict(sorted(by_seat.items())),
        "by_label_and_seat": {
            lbl: dict(sorted(counts.items()))
            for lbl, counts in sorted(by_label_and_seat.items())
        },
        "person_by_seat": dict(sorted(person_by_seat.items())),
        "person_age_by_seat": {
            seat: dict(sorted(ages.items()))
            for seat, ages in sorted(person_age_by_seat.items())
        },
        "child_seat_by_seat": dict(sorted(child_seat_by_seat.items())),
        "item_by_seat": dict(sorted(item_by_seat.items())),
        "co_occupancy": {
            "empty_child_seats": empty_child_seats,
            "person_in_child_seat": person_in_child_seat,
            "duplicate_person_seats": duplicate_person_seats,
            "adult_holding_child_candidates": adult_holding_child_candidates,
        },
    }
