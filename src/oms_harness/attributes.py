# @status: ACTIVE_SSOT
# @ttl: permanent
# @owner: agent-06
# @created: 2026-12-08
# @expires: never
"""Attribute QC inspection and summary for Day 22 OMS bounding boxes."""

from __future__ import annotations

from collections import Counter
from typing import Any

LABELS = ("person", "child_seat", "item")
PERSON_SEATS = ("S1", "S2", "S3", "S4", "S5")
ITEM_SEATS = PERSON_SEATS + ("floor", "other")
AGES = ("adult", "child")
BELTS = ("fastened", "not_fastened", "unknown")


def _parse_bool_flag(value: Any) -> bool | None:
    """Parse a strict boolean attribute or flag; return None when missing."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"true", "1"}:
        return True
    if text in {"false", "0"}:
        return False
    raise ValueError(f"invalid boolean flag: {value!r}")


def _make_finding(
    *,
    rule_id: str,
    severity: str,
    image_uid: str,
    file_name: str,
    annotation_uids: list[str],
    seat: Any,
    description: str,
    priority: int,
    details: dict[str, Any],
) -> dict[str, Any]:
    return {
        "rule_id": rule_id,
        "severity": severity,
        "category": "attribute",
        "image_uid": image_uid,
        "file_name": file_name,
        "annotation_uids": annotation_uids,
        "seat": seat,
        "description": description,
        "priority": priority,
        "details": details,
    }


def _check_enum(
    box: dict[str, Any],
    field: str,
    allowed: tuple[str, ...],
    *,
    image_uid: str,
    file_name: str,
    annotation_uids: list[str],
    seat: Any,
) -> dict[str, Any] | None:
    value = box.get(field)
    if value is None:
        return _make_finding(
            rule_id="E_SCHEMA",
            severity="ERROR",
            image_uid=image_uid,
            file_name=file_name,
            annotation_uids=annotation_uids,
            seat=seat,
            description=f"missing {field}",
            priority=1,
            details={"label": box.get("label"), "field": field, "value": None, "allowed": list(allowed)},
        )
    if value not in allowed:
        return _make_finding(
            rule_id="E_SCHEMA",
            severity="ERROR",
            image_uid=image_uid,
            file_name=file_name,
            annotation_uids=annotation_uids,
            seat=seat,
            description=f"invalid {field}={value!r}",
            priority=1,
            details={"label": box.get("label"), "field": field, "value": value, "allowed": list(allowed)},
        )
    return None


def _check_bool_field(
    box: dict[str, Any],
    field: str,
    *,
    image_uid: str,
    file_name: str,
    annotation_uids: list[str],
    seat: Any,
) -> tuple[bool | None, dict[str, Any] | None]:
    raw = box.get(field)
    if raw is None:
        finding = _make_finding(
            rule_id="E_SCHEMA",
            severity="ERROR",
            image_uid=image_uid,
            file_name=file_name,
            annotation_uids=annotation_uids,
            seat=seat,
            description=f"missing {field}",
            priority=1,
            details={"label": box.get("label"), "field": field, "value": None},
        )
        return None, finding
    try:
        return _parse_bool_flag(raw), None
    except ValueError:
        finding = _make_finding(
            rule_id="E_SCHEMA",
            severity="ERROR",
            image_uid=image_uid,
            file_name=file_name,
            annotation_uids=annotation_uids,
            seat=seat,
            description=f"invalid {field}={raw!r}",
            priority=1,
            details={"label": box.get("label"), "field": field, "value": raw},
        )
        return None, finding


def inspect_attributes(boxes: list[dict], images: dict[str, dict]) -> list[dict]:
    """Inspect OMS box labels, required attributes, and review/consistency flags."""
    findings: list[dict] = []
    images_by_uid = images or {}

    for box in boxes:
        image_uid = box.get("image_uid", "")
        file_name = (images_by_uid.get(image_uid) or {}).get("file_name", "")
        ann_uid = box.get("annotation_uid")
        annotation_uids = [ann_uid] if ann_uid is not None else []
        seat = box.get("seat")
        label = box.get("label")

        if label not in LABELS:
            findings.append(
                _make_finding(
                    rule_id="E_SCHEMA",
                    severity="ERROR",
                    image_uid=image_uid,
                    file_name=file_name,
                    annotation_uids=annotation_uids,
                    seat=seat,
                    description=f"unknown label {label!r}",
                    priority=1,
                    details={"field": "label", "value": label, "allowed": list(LABELS)},
                )
            )
            continue

        occluded_val, occluded_err = _check_bool_field(
            box,
            "occluded",
            image_uid=image_uid,
            file_name=file_name,
            annotation_uids=annotation_uids,
            seat=seat,
        )
        if occluded_err is not None:
            findings.append(occluded_err)

        if label == "person":
            for field, allowed in (("seat", PERSON_SEATS), ("age", AGES), ("belt", BELTS)):
                err = _check_enum(
                    box,
                    field,
                    allowed,
                    image_uid=image_uid,
                    file_name=file_name,
                    annotation_uids=annotation_uids,
                    seat=seat,
                )
                if err is not None:
                    findings.append(err)

            can_review_val, can_review_err = _check_bool_field(
                box,
                "can_review",
                image_uid=image_uid,
                file_name=file_name,
                annotation_uids=annotation_uids,
                seat=seat,
            )
            if can_review_err is not None:
                findings.append(can_review_err)

            age = box.get("age")
            belt = box.get("belt")

            if can_review_val is True:
                findings.append(
                    _make_finding(
                        rule_id="R_PENDING",
                        severity="REVIEW",
                        image_uid=image_uid,
                        file_name=file_name,
                        annotation_uids=annotation_uids,
                        seat=seat,
                        description="can_review is true; human sign-off required",
                        priority=3,
                        details={"age": age, "belt": belt, "can_review": True},
                    )
                )
            elif can_review_val is False and age == "child":
                findings.append(
                    _make_finding(
                        rule_id="R_CHILD_REVIEW_FLAG",
                        severity="REVIEW",
                        image_uid=image_uid,
                        file_name=file_name,
                        annotation_uids=annotation_uids,
                        seat=seat,
                        description="child box has can_review=false; set can_review=true or verify age",
                        priority=2,
                        details={"age": age, "can_review": False},
                    )
                )

            if belt == "fastened" and occluded_val is True:
                findings.append(
                    _make_finding(
                        rule_id="R_BELT_OCC",
                        severity="REVIEW",
                        image_uid=image_uid,
                        file_name=file_name,
                        annotation_uids=annotation_uids,
                        seat=seat,
                        description="belt=fastened on occluded person; verify diagonal shoulder-hip belt visibility",
                        priority=2,
                        details={"belt": belt, "occluded": True},
                    )
                )

            if age == "child" and belt == "fastened":
                findings.append(
                    _make_finding(
                        rule_id="H_CHILD_BELT_FASTENED",
                        severity="REVIEW",
                        image_uid=image_uid,
                        file_name=file_name,
                        annotation_uids=annotation_uids,
                        seat=seat,
                        description="child has belt=fastened; verify car seatbelt vs infant harness evidence",
                        priority=3,
                        details={"age": age, "belt": belt, "occluded": occluded_val},
                    )
                )
        elif label == "child_seat":
            err = _check_enum(
                box,
                "seat",
                PERSON_SEATS,
                image_uid=image_uid,
                file_name=file_name,
                annotation_uids=annotation_uids,
                seat=seat,
            )
            if err is not None:
                findings.append(err)
        elif label == "item":
            err = _check_enum(
                box,
                "seat",
                ITEM_SEATS,
                image_uid=image_uid,
                file_name=file_name,
                annotation_uids=annotation_uids,
                seat=seat,
            )
            if err is not None:
                findings.append(err)

    return findings


def summarize_attributes(boxes: list[dict]) -> dict[str, Any]:
    """Aggregate label and attribute distributions plus QC flag counts across boxes."""
    by_label: Counter[str] = Counter()
    by_seat: Counter[str] = Counter()
    by_age: Counter[str] = Counter()
    by_belt: Counter[str] = Counter()
    can_review_true = 0
    can_review_false = 0
    occluded_true = 0
    occluded_false = 0
    child_without_review_flag = 0
    fastened_while_occluded = 0
    child_belt_fastened = 0

    for box in boxes:
        label = box.get("label")
        by_label[str(label) if label is not None else "<missing>"] += 1

        seat = box.get("seat")
        by_seat[str(seat) if seat is not None else "<missing>"] += 1

        try:
            occ_val = _parse_bool_flag(box.get("occluded"))
        except ValueError:
            occ_val = None
        if occ_val is True:
            occluded_true += 1
        elif occ_val is False:
            occluded_false += 1

        if label == "person":
            age = box.get("age")
            by_age[str(age) if age is not None else "<missing>"] += 1

            belt = box.get("belt")
            by_belt[str(belt) if belt is not None else "<missing>"] += 1

            try:
                rev_val = _parse_bool_flag(box.get("can_review"))
            except ValueError:
                rev_val = None
            if rev_val is True:
                can_review_true += 1
            elif rev_val is False:
                can_review_false += 1

            if age == "child" and rev_val is False:
                child_without_review_flag += 1
            if belt == "fastened" and occ_val is True:
                fastened_while_occluded += 1
            if age == "child" and belt == "fastened":
                child_belt_fastened += 1

    schema_errors = [f for f in inspect_attributes(boxes, {}) if f["rule_id"] == "E_SCHEMA"]
    invalid_boxes = {uid for f in schema_errors for uid in f["annotation_uids"]}

    return {
        "total_boxes": len(boxes),
        "by_label": dict(by_label),
        "by_seat": dict(by_seat),
        "person_count": by_label.get("person", 0),
        "by_age": dict(by_age),
        "by_belt": dict(by_belt),
        "can_review_true": can_review_true,
        "can_review_false": can_review_false,
        "occluded_true": occluded_true,
        "occluded_false": occluded_false,
        "child_without_review_flag": child_without_review_flag,
        "fastened_while_occluded": fastened_while_occluded,
        "child_belt_fastened": child_belt_fastened,
        "schema_error_count": len(schema_errors),
        "invalid_attribute_boxes": len(invalid_boxes),
    }
