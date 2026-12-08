# @status: ACTIVE_SSOT
# @ttl: permanent
# @owner: agent-09
# @created: 2026-12-08
# @expires: never
"""OMS Quality Harness for Day 22 In-Cabin OMS + Pose 17 annotation QA."""

from __future__ import annotations

from src.oms_harness.dashboard import generate_dashboard
from src.oms_harness.parser import load_lab_context, load_manifest, parse_cvat_xml, parse_input
from src.oms_harness.pipeline import audit_payload, run_audit, run_compare, write_audit_outputs
from src.oms_harness.visualizer import (
    enhance_dark_image,
    generate_compare_sheets,
    generate_visuals,
    render_oms_overlay,
    render_pose_overlay,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "load_lab_context",
    "load_manifest",
    "parse_cvat_xml",
    "parse_input",
    "audit_payload",
    "run_audit",
    "run_compare",
    "write_audit_outputs",
    "enhance_dark_image",
    "render_oms_overlay",
    "render_pose_overlay",
    "generate_visuals",
    "generate_compare_sheets",
    "generate_dashboard",
]
