# @status: ACTIVE_SSOT
# @ttl: permanent
# @owner: agent-09
# @created: 2026-12-08
# @expires: never
"""Safe CVAT 1.1 XML parser and Day 22 lab context loader."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from defusedxml import ElementTree as ET

try:
    from oms_lab.normalize import load_manifest_by_name, normalize_xml, read_jsonl
except ImportError:  # pragma: no cover - fallback when oms_lab is unavailable
    load_manifest_by_name = None
    normalize_xml = None
    read_jsonl = None


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _resolve_repo_root(config_path: Path) -> Path:
    resolved = config_path.resolve()
    if resolved.parent.name == "config":
        return resolved.parent.parent
    return resolved.parent


def _resolve_rel(root: Path, value: str | Path) -> Path:
    candidate = Path(value)
    if candidate.is_absolute():
        return candidate
    if (root / candidate).exists():
        return (root / candidate).resolve()
    return candidate.resolve()


def load_lab_context(config_path: str | Path = "config/lab.yaml") -> dict[str, Any]:
    """Load lab.yaml, thresholds, seat_map, oms_v1 schema, and pose17_v1 schema."""
    cfg_path = Path(config_path)
    if not cfg_path.is_file():
        raise FileNotFoundError(f"Lab config not found: {cfg_path}")

    root = _resolve_repo_root(cfg_path)
    lab = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}

    thresholds_path = _resolve_rel(root, lab.get("thresholds", "config/thresholds.yaml"))
    seat_map_path = _resolve_rel(root, lab.get("seat_map", "config/seat_maps/zoe_rear.json"))
    schema_version = lab.get("schema_version", "oms_v1")
    pose_schema_name = lab.get("pose_schema", "pose17_v1")
    oms_schema_path = _resolve_rel(root, f"config/schema/{schema_version}.json")
    pose_schema_path = _resolve_rel(root, f"config/schema/{pose_schema_name}.json")
    images_dir = _resolve_rel(root, lab.get("images_dir", "data/images"))
    manifest_path = _resolve_rel(root, lab.get("manifest", "data/manifests/images.jsonl"))

    thresholds = yaml.safe_load(thresholds_path.read_text(encoding="utf-8")) or {}
    seat_map = json.loads(seat_map_path.read_text(encoding="utf-8"))
    oms_schema = json.loads(oms_schema_path.read_text(encoding="utf-8"))
    pose_schema = json.loads(pose_schema_path.read_text(encoding="utf-8"))

    return {
        "root": root,
        "config_path": cfg_path.resolve(),
        "lab": lab,
        "thresholds": thresholds,
        "seat_map": seat_map,
        "oms_schema": oms_schema,
        "pose_schema": pose_schema,
        "images_dir": images_dir,
        "manifest_path": manifest_path,
    }


def load_manifest(manifest_path: str | Path | None) -> dict[str, dict[str, Any]]:
    """Load images.jsonl manifest keyed by file_name."""
    if manifest_path is None:
        return {}
    path = Path(manifest_path)
    if not path.is_file():
        return {}
    if load_manifest_by_name is not None:
        return load_manifest_by_name(path)
    out: dict[str, dict[str, Any]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            out[row["file_name"]] = row
    return out


def _validate_xml_safety(path: Path) -> bytes:
    """Strictly forbid DTD and external entity declarations before parsing."""
    raw = path.read_bytes()
    upper = raw.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise ValueError(f"Rejected unsafe XML containing DTD/ENTITY declaration: {path}")
    # Also parse once with defusedxml forbid_dtd=True to enforce XML well-formedness & safety.
    root = ET.fromstring(raw, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    if root.tag != "annotations":
        raise ValueError(f"Not a CVAT annotations XML (root={root.tag!r}): {path}")
    return raw


def parse_cvat_xml(
    xml_path: str | Path,
    manifest: dict[str, dict[str, Any]] | None = None,
    *,
    reject_metadata: bool = False,
) -> dict[str, Any]:
    """Safely parse a single CVAT 1.1 XML file into a unified payload with provenance."""
    path = Path(xml_path)
    if not path.is_file():
        raise FileNotFoundError(f"XML file not found: {path}")

    raw = _validate_xml_safety(path)
    digest = _sha256_bytes(raw)
    manifest = manifest or {}

    if normalize_xml is not None:
        payload = normalize_xml(path, manifest=manifest, reject_metadata=reject_metadata)
    else:  # pragma: no cover
        raise RuntimeError("oms_lab.normalize is required for XML normalization")

    for box in payload["boxes"]:
        box.setdefault("source_file", path.name)
    for pose in payload["poses"]:
        pose.setdefault("source_file", path.name)

    payload["provenance"] = {
        "export_sha256": digest,
        "source": str(path.resolve()),
        "sources": [
            {
                "path": str(path.resolve()),
                "file_name": path.name,
                "sha256": digest,
                "size_bytes": len(raw),
            }
        ],
        "parsed_at_utc": _utc_now_iso(),
        "n_files": 1,
    }
    return payload


def _parse_normalized_dir(directory: Path) -> dict[str, Any]:
    """Load an already-normalized directory containing images/boxes/poses jsonl."""
    def _read_rows(file_path: Path) -> list[dict[str, Any]]:
        if read_jsonl is not None:
            return read_jsonl(file_path)
        if not file_path.is_file():
            return []
        return [json.loads(line) for line in file_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    images = _read_rows(directory / "images.jsonl")
    boxes = _read_rows(directory / "boxes.jsonl")
    poses = _read_rows(directory / "poses.jsonl")
    warnings_path = directory / "parse_warnings.json"
    warnings = json.loads(warnings_path.read_text(encoding="utf-8")) if warnings_path.is_file() else []

    hasher = hashlib.sha256()
    sources = []
    for name in ("images.jsonl", "boxes.jsonl", "poses.jsonl"):
        fp = directory / name
        if fp.is_file():
            data = fp.read_bytes()
            hasher.update(data)
            sources.append(
                {
                    "path": str(fp.resolve()),
                    "file_name": name,
                    "sha256": _sha256_bytes(data),
                    "size_bytes": len(data),
                }
            )
    return {
        "images": images,
        "boxes": boxes,
        "poses": poses,
        "warnings": warnings,
        "provenance": {
            "export_sha256": hasher.hexdigest(),
            "source": str(directory.resolve()),
            "sources": sources,
            "parsed_at_utc": _utc_now_iso(),
            "n_files": len(sources),
        },
    }


def parse_input(
    input_path: str | Path,
    manifest: dict[str, dict[str, Any]] | None = None,
    *,
    reject_metadata: bool = False,
) -> dict[str, Any]:
    """Parse a single CVAT XML file, a directory of XML files, or a normalized JSONL directory."""
    path = Path(input_path)
    if not path.exists():
        raise FileNotFoundError(f"Input path does not exist: {path}")

    if path.is_file():
        return parse_cvat_xml(path, manifest=manifest, reject_metadata=reject_metadata)

    # Check if directory is already a normalized directory (images.jsonl + boxes.jsonl)
    if (path / "images.jsonl").is_file() and (path / "boxes.jsonl").is_file():
        return _parse_normalized_dir(path)

    xml_files = sorted(p for p in path.rglob("*.xml") if p.is_file())
    if not xml_files:
        raise FileNotFoundError(f"No .xml files found in directory: {path}")

    images_by_uid: dict[str, dict[str, Any]] = {}
    boxes: list[dict[str, Any]] = []
    poses: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    combined_hasher = hashlib.sha256()

    box_counters: dict[str, int] = {}
    pose_counters: dict[str, int] = {}

    for xml_file in xml_files:
        sub = parse_cvat_xml(xml_file, manifest=manifest, reject_metadata=reject_metadata)
        src_entry = sub["provenance"]["sources"][0]
        sources.append(src_entry)
        combined_hasher.update(src_entry["sha256"].encode("ascii"))

        for img in sub["images"]:
            uid = img["image_uid"]
            if uid not in images_by_uid:
                images_by_uid[uid] = dict(img)
            else:
                existing = images_by_uid[uid]
                if (existing["width"], existing["height"]) != (img["width"], img["height"]):
                    warnings.append(
                        {
                            "image": img["file_name"],
                            "problem": (
                                f"dimension mismatch across XMLs: "
                                f"{existing['width']}x{existing['height']} vs {img['width']}x{img['height']}"
                            ),
                        }
                    )

        for box in sub["boxes"]:
            uid = box["image_uid"]
            box_counters[uid] = box_counters.get(uid, 0) + 1
            rec = dict(box)
            if len(xml_files) > 1:
                rec["annotation_uid"] = f"{uid}-b{box_counters[uid]}"
            boxes.append(rec)

        for pose in sub["poses"]:
            uid = pose["image_uid"]
            pose_counters[uid] = pose_counters.get(uid, 0) + 1
            rec = dict(pose)
            if len(xml_files) > 1:
                rec["annotation_uid"] = f"{uid}-p{pose_counters[uid]}"
            poses.append(rec)

        for w in sub["warnings"]:
            entry = dict(w)
            entry.setdefault("source_file", xml_file.name)
            warnings.append(entry)

    return {
        "images": list(images_by_uid.values()),
        "boxes": boxes,
        "poses": poses,
        "warnings": warnings,
        "provenance": {
            "export_sha256": combined_hasher.hexdigest(),
            "source": str(path.resolve()),
            "sources": sources,
            "parsed_at_utc": _utc_now_iso(),
            "n_files": len(xml_files),
        },
    }
