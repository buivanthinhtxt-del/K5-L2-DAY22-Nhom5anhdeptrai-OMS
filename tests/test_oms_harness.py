# @status: ACTIVE_SSOT
# @ttl: permanent
# @owner: orchestrator
# @created: 2026-12-08
# @expires: never
"""Comprehensive unit & integration tests for OMS Quality Harness (src.oms_harness)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from src.oms_harness.attributes import inspect_attributes, summarize_attributes
from src.oms_harness.compare import compare_snapshots
from src.oms_harness.geometry import box_area, compute_iou, inspect_geometry, short_side
from src.oms_harness.parser import load_lab_context, parse_input
from src.oms_harness.pipeline import audit_payload, run_audit, run_compare
from src.oms_harness.pose_inspector import classify_pose_scope, inspect_poses, summarize_poses
from src.oms_harness.seat_rules import inspect_seats, summarize_seat_distribution

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "lab.yaml"
DEMO_MANIFEST = ROOT / "data" / "manifests" / "images.jsonl"
DEMO_D2 = ROOT / "demo" / "checkpoints" / "D2_with_errors.xml"
DEMO_D3 = ROOT / "demo" / "checkpoints" / "D3_corrected.xml"


def _sample_images() -> dict[str, dict]:
    return {
        "img1": {"image_uid": "img1", "file_name": "d22_d01.jpg", "width": 960, "height": 640},
    }


def _make_pose_points(
    *,
    visible_ids: set[int] | None = None,
    occluded_ids: set[int] | None = None,
    overrides: dict[int, tuple[float | None, float | None, str]] | None = None,
) -> list[dict]:
    """Build a valid 17-point skeleton in S3 (x ~ 150..350) obeying image-side convention."""
    visible_ids = set(range(1, 18)) if visible_ids is None else visible_ids
    occluded_ids = occluded_ids or set()
    overrides = overrides or {}
    base_coords = {
        1: (250.0, 140.0),   # nose
        2: (270.0, 130.0),   # eye_image_right (even -> larger x)
        3: (230.0, 130.0),   # eye_image_left (odd -> smaller x)
        4: (290.0, 140.0),   # ear_image_right
        5: (210.0, 140.0),   # ear_image_left
        6: (300.0, 220.0),   # shoulder_image_right
        7: (200.0, 220.0),   # shoulder_image_left
        8: (320.0, 310.0),   # elbow_image_right
        9: (180.0, 310.0),   # elbow_image_left
        10: (330.0, 390.0),  # wrist_image_right
        11: (170.0, 390.0),  # wrist_image_left
        12: (285.0, 420.0),  # hip_image_right
        13: (215.0, 420.0),  # hip_image_left
        14: (290.0, 520.0),  # knee_image_right
        15: (210.0, 520.0),  # knee_image_left
        16: (295.0, 610.0),  # ankle_image_right
        17: (205.0, 610.0),  # ankle_image_left
    }
    pts = []
    for pid in range(1, 18):
        if pid in overrides:
            x, y, state = overrides[pid]
        elif pid in visible_ids:
            x, y = base_coords[pid]
            state = "visible"
        elif pid in occluded_ids:
            x, y = base_coords[pid]
            state = "occluded"
        else:
            x, y = None, None
            state = "outside"
        pts.append({"id": pid, "x": x, "y": y, "state": state})
    return pts


# ---------------------------------------------------------------------------
# 1. Geometry rules & valid exemptions
# ---------------------------------------------------------------------------
def test_geometry_rules_and_person_child_seat_exemption():
    images = _sample_images()
    thresholds = {"item_min_short_side_px": 20}
    boxes = [
        # Non-finite / inverted
        {"image_uid": "img1", "annotation_uid": "b1", "label": "person", "bbox": [200, 200, 100, 300], "occluded": False, "seat": "S3"},
        # Out of bounds
        {"image_uid": "img1", "annotation_uid": "b2", "label": "person", "bbox": [10, 10, 970, 300], "occluded": True, "seat": "S3"},
        # Same-class duplicate (IoU > 0.70)
        {"image_uid": "img1", "annotation_uid": "b3", "label": "item", "bbox": [100, 100, 200, 200], "occluded": False, "seat": "S3"},
        {"image_uid": "img1", "annotation_uid": "b4", "label": "item", "bbox": [105, 105, 200, 200], "occluded": False, "seat": "S3"},
        # Valid person + child_seat high overlap -> MUST NOT trigger H_DUP_BOX_CROSS_CLASS
        {"image_uid": "img1", "annotation_uid": "b5", "label": "person", "bbox": [600, 200, 800, 500], "occluded": False, "seat": "S5"},
        {"image_uid": "img1", "annotation_uid": "b6", "label": "child_seat", "bbox": [602, 202, 798, 498], "occluded": False, "seat": "S5"},
        # Small item (< 20px) + edge truncated unflagged
        {"image_uid": "img1", "annotation_uid": "b7", "label": "item", "bbox": [0, 300, 15, 340], "occluded": False, "seat": "floor"},
        # Tiny person (< 20px)
        {"image_uid": "img1", "annotation_uid": "b8", "label": "person", "bbox": [450, 300, 465, 340], "occluded": False, "seat": "S4"},
        # Oversized box (>85% image area)
        {"image_uid": "img1", "annotation_uid": "b9", "label": "item", "bbox": [5, 5, 955, 635], "occluded": True, "seat": "other"},
    ]
    findings = inspect_geometry(boxes, images, thresholds)
    rule_ids = {f["rule_id"] for f in findings}
    assert "E_BBOX_NONFINITE" in rule_ids
    assert "E_BBOX_OUT_OF_BOUNDS" in rule_ids
    assert "H_DUP_BOX_SAME_CLASS" in rule_ids
    assert "H_DUP_BOX_CROSS_CLASS" not in rule_ids  # person + child_seat exempted
    assert "R_SMALL_ITEM" in rule_ids
    assert "H_TINY_NON_ITEM" in rule_ids
    assert "H_OVERSIZED_BOX" in rule_ids
    assert "H_EDGE_TRUNC_UNFLAGGED" in rule_ids
    assert compute_iou([0, 0, 10, 10], [0, 0, 10, 10]) == pytest.approx(1.0)
    assert short_side([10, 20, 40, 35]) == pytest.approx(15.0)
    assert box_area([0, 0, 10, 20]) == pytest.approx(200.0)


# ---------------------------------------------------------------------------
# 2. Seat rules & adult-holding-child exception
# ---------------------------------------------------------------------------
def test_seat_rules_and_valid_exceptions():
    ctx = load_lab_context(CONFIG_PATH)
    images = _sample_images()
    boxes = [
        # Invalid seat S1 (not_present on zoe_rear_v1) -> ERROR
        {"image_uid": "img1", "annotation_uid": "b1", "label": "person", "bbox": [100, 100, 300, 500], "seat": "S1", "age": "child"},
        # Adult holding child on S3 -> REVIEW with adult_holding_child_candidate=True
        {"image_uid": "img1", "annotation_uid": "b2", "label": "person", "bbox": [100, 100, 320, 580], "seat": "S3", "age": "adult"},
        {"image_uid": "img1", "annotation_uid": "b3", "label": "person", "bbox": [140, 260, 280, 520], "seat": "S3", "age": "child"},
        # Empty child_seat on S5 -> INFO
        {"image_uid": "img1", "annotation_uid": "b4", "label": "child_seat", "bbox": [650, 200, 900, 600], "seat": "S5"},
        # Band mismatch (box centered on S5 right side, labeled S3) -> REVIEW (never ERROR!)
        {"image_uid": "img1", "annotation_uid": "b5", "label": "child_seat", "bbox": [700, 200, 900, 500], "seat": "S3"},
    ]
    findings = inspect_seats(boxes, images, ctx["seat_map"])
    by_rule = {f["rule_id"]: f for f in findings}
    assert by_rule["E_SEAT_LAYOUT"]["severity"] == "ERROR"
    assert by_rule["R_CHILD_DRIVER"]["severity"] == "REVIEW"
    assert by_rule["R_DUP_SEAT"]["severity"] == "REVIEW"
    assert by_rule["R_DUP_SEAT"]["details"]["adult_holding_child_candidate"] is True
    assert by_rule["H_SEAT_BAND_MISMATCH"]["severity"] == "REVIEW"
    assert by_rule["I_EMPTY_CHILD_SEAT"]["severity"] == "INFO"
    summary = summarize_seat_distribution(boxes)
    assert summary["total_boxes"] == 5


# ---------------------------------------------------------------------------
# 3. Attribute rules
# ---------------------------------------------------------------------------
def test_attribute_rules():
    images = _sample_images()
    boxes = [
        # Child with can_review=False -> R_CHILD_REVIEW_FLAG + H_CHILD_BELT_FASTENED + R_BELT_OCC
        {
            "image_uid": "img1", "annotation_uid": "b1", "label": "person",
            "bbox": [100, 100, 300, 400], "occluded": True,
            "seat": "S3", "age": "child", "belt": "fastened", "can_review": False,
        },
        # Missing age & bad label
        {
            "image_uid": "img1", "annotation_uid": "b2", "label": "person",
            "bbox": [600, 100, 800, 400], "occluded": False,
            "seat": "S5", "age": None, "belt": "unknown", "can_review": True,
        },
    ]
    findings = inspect_attributes(boxes, images)
    rule_ids = {f["rule_id"] for f in findings}
    assert "R_CHILD_REVIEW_FLAG" in rule_ids
    assert "R_BELT_OCC" in rule_ids
    assert "H_CHILD_BELT_FASTENED" in rule_ids
    assert "E_SCHEMA" in rule_ids
    assert "R_PENDING" in rule_ids
    summary = summarize_attributes(boxes)
    assert summary["total_boxes"] == 2


# ---------------------------------------------------------------------------
# 4. Pose 17 rules & image-side convention
# ---------------------------------------------------------------------------
def test_pose_17_rules_and_scope():
    ctx = load_lab_context(CONFIG_PATH)
    images = _sample_images()
    boxes = [
        {"image_uid": "img1", "annotation_uid": "b1", "label": "person", "bbox": [150, 100, 360, 620], "seat": "S3", "age": "adult"},
    ]

    # Clean IN_SCOPE pose
    clean_pose = {
        "image_uid": "img1", "annotation_uid": "p_clean", "label": "person",
        "seat": "S3", "points": _make_pose_points(),
    }
    assert classify_pose_scope(clean_pose["points"]) == "IN_SCOPE"
    clean_findings = inspect_poses([clean_pose], boxes, images, ctx["seat_map"], ctx["pose_schema"])
    assert not [f for f in clean_findings if f["severity"] in {"ERROR", "REVIEW"}]

    # UNCERTAIN_SCOPE + fake (0,0) visible + side swap (shoulder 6 left of shoulder 7)
    tricky_pts = _make_pose_points(
        visible_ids={1, 6, 7},
        occluded_ids={2},
        overrides={
            1: (0.5, 0.5, "visible"),       # fake origin -> H_POSE_FAKE_ORIGIN
            6: (180.0, 220.0, "visible"),   # image-right placed LEFT of 7 -> H_POSE_SIDE_SWAP
            7: (300.0, 220.0, "visible"),
        },
    )
    assert classify_pose_scope(tricky_pts) == "UNCERTAIN_SCOPE"
    tricky_pose = {
        "image_uid": "img1", "annotation_uid": "p_tricky", "label": "person",
        "seat": "S3", "points": tricky_pts,
    }
    tricky_findings = inspect_poses([tricky_pose], boxes, images, ctx["seat_map"], ctx["pose_schema"])
    tricky_rules = {f["rule_id"]: f["severity"] for f in tricky_findings}
    assert tricky_rules["R_SCOPE"] == "REVIEW"
    assert tricky_rules["H_POSE_FAKE_ORIGIN"] == "REVIEW"
    assert tricky_rules["H_POSE_SIDE_SWAP"] == "REVIEW"  # strictly REVIEW, never ERROR!

    # Error pose: invalid seat S1 + missing person box at S5 + wrong ID count
    bad_pose = {
        "image_uid": "img1", "annotation_uid": "p_bad", "label": "child_seat",
        "seat": "S1", "points": [{"id": 1, "x": 1000.0, "y": 50.0, "state": "visible"}],
    }
    bad_findings = inspect_poses([bad_pose], boxes, images, ctx["seat_map"], ctx["pose_schema"])
    bad_rules = {f["rule_id"] for f in bad_findings}
    assert {"E_POSE_LABEL", "E_POSE_IDS", "E_POSE_GEOM", "E_POSE_SEAT", "E_POSE_NO_PERSON_BOX"} <= bad_rules
    pose_summary = summarize_poses([clean_pose, tricky_pose])
    assert pose_summary["total_poses"] == 2


# ---------------------------------------------------------------------------
# 5. Independent review / BEFORE vs AFTER comparison
# ---------------------------------------------------------------------------
def test_compare_snapshots_demo_d2_vs_d3():
    from oms_lab.normalize import load_manifest_by_name
    manifest = load_manifest_by_name(DEMO_MANIFEST)
    d2 = parse_input(DEMO_D2, manifest=manifest)
    d3 = parse_input(DEMO_D3, manifest=manifest)
    diff = compare_snapshots(d2, d3, min_iou=0.5)
    s = diff["summary"]
    assert s["matched_boxes"] == 8
    assert s["added_boxes"] == 2
    assert s["removed_boxes"] == 0
    assert s["attr_changes"] == 1
    assert s["total_disagreements"] == 3


# ---------------------------------------------------------------------------
# 6. Parser security (DTD/ENTITY rejection) & full CLI integration
# ---------------------------------------------------------------------------
def test_parser_rejects_xxe_doctype(tmp_path: Path):
    evil = tmp_path / "evil.xml"
    evil.write_text('<!DOCTYPE foo [<!ENTITY xxe "bad">]><annotations></annotations>', encoding="utf-8")
    with pytest.raises(ValueError):
        parse_input(evil)


def test_cli_end_to_end_demo_pipeline(tmp_path: Path):
    audit_out = tmp_path / "audit"
    vis_out = tmp_path / "visuals"
    cmp_out = tmp_path / "compare"
    dash_out = tmp_path / "dashboard.html"

    # 1. audit
    res = subprocess.run(
        [sys.executable, "-m", "src.oms_harness", "audit",
         "--input", str(DEMO_D2), "--manifest", str(DEMO_MANIFEST),
         "--config", str(CONFIG_PATH), "--out", str(audit_out)],
        cwd=ROOT, capture_output=True, text=True, check=True,
    )
    summary = json.loads((audit_out / "summary.json").read_text(encoding="utf-8"))
    assert summary["summary"]["n_images"] == 6
    assert summary["summary"]["n_error"] == 1

    # 2. visualize (--enhance-dark)
    subprocess.run(
        [sys.executable, "-m", "src.oms_harness", "visualize",
         "--input", str(DEMO_D2), "--images-dir", str(ROOT / "data" / "images"),
         "--manifest", str(DEMO_MANIFEST), "--config", str(CONFIG_PATH),
         "--out", str(vis_out), "--enhance-dark"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    )
    assert len(list((vis_out / "overlays").glob("*.png"))) == 6

    # 3. compare
    subprocess.run(
        [sys.executable, "-m", "src.oms_harness", "compare",
         "--before", str(DEMO_D2), "--after", str(DEMO_D3),
         "--images-dir", str(ROOT / "data" / "images"),
         "--manifest", str(DEMO_MANIFEST), "--config", str(CONFIG_PATH),
         "--out", str(cmp_out)],
        cwd=ROOT, capture_output=True, text=True, check=True,
    )
    cmp_json = json.loads((cmp_out / "compare_report.json").read_text(encoding="utf-8"))
    assert cmp_json["audit_delta"]["boxes"] == 2
    assert cmp_json["audit_delta"]["error"] == -1

    # 4. dashboard
    subprocess.run(
        [sys.executable, "-m", "src.oms_harness", "dashboard",
         "--audit-dir", str(audit_out), "--compare-dir", str(cmp_out),
         "--visuals-dir", str(vis_out), "--out", str(dash_out)],
        cwd=ROOT, capture_output=True, text=True, check=True,
    )
    html = dash_out.read_text(encoding="utf-8")
    assert "OMS Quality Harness" in html
    assert "backdrop-filter" not in html  # Light mode, no glassmorphism
