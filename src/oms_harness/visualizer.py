# @status: ACTIVE_SSOT
# @ttl: permanent
# @owner: agent-09
# @created: 2026-12-08
# @expires: never
"""Pillow-based visual evidence generator for OMS boxes, Pose 17 skeletons, crops, and comparisons."""

from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

CLASS_COLORS: dict[str, tuple[int, int, int]] = {
    "person": (37, 99, 235),       # #2563eb
    "child_seat": (124, 58, 237),  # #7c3aed
    "item": (217, 119, 6),         # #d97706
}
DEFAULT_CLASS_COLOR = (71, 85, 105)  # #475569

SEVERITY_COLORS: dict[str, tuple[int, int, int]] = {
    "ERROR": (220, 38, 38),    # #dc2626
    "REVIEW": (217, 119, 6),   # #d97706
    "INFO": (37, 99, 235),     # #2563eb
}

POSE_NOSE_COLOR = (245, 158, 11)     # #f59e0b (amber)
POSE_RIGHT_COLOR = (37, 99, 235)     # #2563eb (blue, even IDs: image-right)
POSE_LEFT_COLOR = (16, 185, 129)     # #10b981 (emerald, odd IDs >= 3: image-left)
POSE_EDGE_MIXED = (100, 116, 139)    # #64748b


def _load_font(size: int = 13) -> ImageFont.ImageFont:
    for font_name in ("arial.ttf", "DejaVuSans.ttf", "SegoeUI.ttf", "consola.ttf"):
        try:
            return ImageFont.truetype(font_name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def enhance_dark_image(img: Image.Image, gamma: float = 0.55) -> Image.Image:
    """Apply gamma correction (gamma < 1 brightens shadows) for dark SVIRO cabin frames."""
    rgb = img.convert("RGB")
    arr = np.asarray(rgb, dtype=np.float32) / 255.0
    boosted = np.clip(np.power(arr, gamma) * 255.0, 0, 255).astype(np.uint8)
    return Image.fromarray(boosted, mode="RGB")


def _draw_dashed_line(
    draw: ImageDraw.ImageDraw,
    p1: tuple[float, float],
    p2: tuple[float, float],
    color: tuple[int, int, int],
    width: int = 2,
    dash_len: float = 6.0,
    gap_len: float = 4.0,
) -> None:
    x1, y1 = p1
    x2, y2 = p2
    dx, dy = x2 - x1, y2 - y1
    dist = math.hypot(dx, dy)
    if dist < 1e-3:
        return
    ux, uy = dx / dist, dy / dist
    pos = 0.0
    while pos < dist:
        end = min(pos + dash_len, dist)
        draw.line(
            [(x1 + ux * pos, y1 + uy * pos), (x1 + ux * end, y1 + uy * end)],
            fill=color,
            width=width,
        )
        pos += dash_len + gap_len


def _draw_badge(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    text: str,
    bg_color: tuple[int, int, int],
    img_w: int,
    img_h: int,
    font: ImageFont.ImageFont,
) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad_x, pad_y = 5, 3
    bw = tw + pad_x * 2
    bh = th + pad_y * 2

    bx = max(0, min(int(x), max(0, img_w - bw)))
    by = int(y) - bh - 2
    if by < 0:
        by = max(0, min(int(y) + 2, max(0, img_h - bh)))

    draw.rectangle([bx, by, bx + bw, by + bh], fill=bg_color)
    draw.text((bx + pad_x, by + pad_y - 1), text, fill=(255, 255, 255), font=font)


def _draw_seat_guides(
    draw: ImageDraw.ImageDraw,
    img_w: int,
    img_h: int,
    seat_map: dict[str, Any] | None,
    font: ImageFont.ImageFont,
) -> None:
    if not seat_map:
        return
    bands = seat_map.get("bands_x_fraction") or {}
    boundaries: set[float] = set()
    for seat_name, span in bands.items():
        if not isinstance(span, (list, tuple)) or len(span) != 2:
            continue
        x_start, x_end = float(span[0]), float(span[1])
        if 0.0 < x_start < 1.0:
            boundaries.add(x_start)
        if 0.0 < x_end < 1.0:
            boundaries.add(x_end)
        cx = int(((x_start + x_end) * 0.5) * img_w)
        label = f"{seat_name}"
        bbox = draw.textbbox((0, 0), label, font=font)
        tw = bbox[2] - bbox[0]
        draw.rectangle([cx - tw // 2 - 4, 4, cx + tw // 2 + 4, 22], fill=(15, 23, 42))
        draw.text((cx - tw // 2, 6), label, fill=(248, 250, 252), font=font)

    for frac in sorted(boundaries):
        gx = int(frac * img_w)
        _draw_dashed_line(draw, (gx, 0), (gx, img_h), color=(148, 163, 184), width=1, dash_len=8, gap_len=6)


def _format_box_badge(box: dict[str, Any], severity: str | None) -> str:
    short_id = str(box.get("annotation_uid", "")).split("-")[-1]
    parts = [short_id, str(box.get("label", "?"))]
    if box.get("seat"):
        parts.append(str(box["seat"]))
    if box.get("label") == "person":
        if box.get("age"):
            parts.append(str(box["age"]))
        if box.get("belt"):
            belt_short = {"fastened": "belt:Y", "not_fastened": "belt:N", "unknown": "belt:?"}.get(
                str(box["belt"]), f"belt:{box['belt']}"
            )
            parts.append(belt_short)
        if box.get("can_review") is True:
            parts.append("rev:1")
    if box.get("occluded") is True:
        parts.append("occ:1")
    if severity:
        parts.append(f"[{severity}]")
    return " | ".join(parts)


def _finite_bbox(bbox: Any) -> tuple[float, float, float, float] | None:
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


def render_oms_overlay(
    image: Image.Image,
    boxes: list[dict[str, Any]],
    issues_by_uid: dict[str, list[dict[str, Any]]] | None = None,
    seat_map: dict[str, Any] | None = None,
    *,
    enhance_dark: bool = False,
) -> Image.Image:
    """Render OMS bounding boxes, badges, seat guides, and issue highlights onto a copy of image."""
    canvas = enhance_dark_image(image) if enhance_dark else image.convert("RGB").copy()
    draw = ImageDraw.Draw(canvas)
    font = _load_font(12)
    issues_by_uid = issues_by_uid or {}

    _draw_seat_guides(draw, canvas.width, canvas.height, seat_map, font)

    for box in boxes:
        coords = _finite_bbox(box.get("bbox"))
        if coords is None:
            continue
        x1, y1, x2, y2 = coords
        ann_uid = box.get("annotation_uid", "")
        box_issues = issues_by_uid.get(ann_uid, [])

        top_sev: str | None = None
        if any(i.get("severity") == "ERROR" for i in box_issues):
            top_sev = "ERROR"
        elif any(i.get("severity") == "REVIEW" for i in box_issues):
            top_sev = "REVIEW"

        base_color = CLASS_COLORS.get(box.get("label", ""), DEFAULT_CLASS_COLOR)
        outline_color = SEVERITY_COLORS[top_sev] if top_sev else base_color
        line_w = 4 if top_sev == "ERROR" else (3 if top_sev == "REVIEW" else 2)

        draw.rectangle([x1, y1, x2, y2], outline=outline_color, width=line_w)
        if top_sev:
            # Draw subtle inner class-color rectangle so class remains obvious under highlight
            draw.rectangle([x1 + line_w, y1 + line_w, x2 - line_w, y2 - line_w], outline=base_color, width=1)

        badge_text = _format_box_badge(box, top_sev)
        _draw_badge(draw, x1, y1, badge_text, outline_color, canvas.width, canvas.height, font)

    return canvas


def _keypoint_color(pid: int) -> tuple[int, int, int]:
    if pid == 1:
        return POSE_NOSE_COLOR
    return POSE_RIGHT_COLOR if pid % 2 == 0 else POSE_LEFT_COLOR


def render_pose_overlay(
    image: Image.Image,
    poses: list[dict[str, Any]],
    pose_schema: dict[str, Any],
    *,
    enhance_dark: bool = False,
) -> Image.Image:
    """Render Pose 17 skeletons: blue=image-right (even), emerald=image-left (odd), amber=nose."""
    canvas = enhance_dark_image(image) if enhance_dark else image.convert("RGB").copy()
    draw = ImageDraw.Draw(canvas)
    font = _load_font(11)
    edges = pose_schema.get("edges") or []

    for pose in poses:
        pts_by_id: dict[int, dict[str, Any]] = {}
        for pt in pose.get("points") or []:
            pid = pt.get("id")
            if isinstance(pid, int):
                pts_by_id[pid] = pt

        # Draw edges first
        for a, b in edges:
            pa = pts_by_id.get(a)
            pb = pts_by_id.get(b)
            if not pa or not pb:
                continue
            if pa.get("state") == "outside" or pb.get("state") == "outside":
                continue
            if pa.get("x") is None or pa.get("y") is None or pb.get("x") is None or pb.get("y") is None:
                continue
            p1 = (float(pa["x"]), float(pa["y"]))
            p2 = (float(pb["x"]), float(pb["y"]))
            if not all(math.isfinite(v) for v in (*p1, *p2)):
                continue

            if a % 2 == 0 and b % 2 == 0:
                edge_color = POSE_RIGHT_COLOR
            elif a % 2 == 1 and b % 2 == 1 and a > 1 and b > 1:
                edge_color = POSE_LEFT_COLOR
            else:
                edge_color = POSE_EDGE_MIXED

            if pa.get("state") == "occluded" or pb.get("state") == "occluded":
                _draw_dashed_line(draw, p1, p2, edge_color, width=2, dash_len=5, gap_len=4)
            else:
                draw.line([p1, p2], fill=edge_color, width=2)

        # Draw keypoints on top
        for pid, pt in sorted(pts_by_id.items()):
            state = pt.get("state")
            if state == "outside":
                continue
            x, y = pt.get("x"), pt.get("y")
            if x is None or y is None:
                continue
            fx, fy = float(x), float(y)
            if not (math.isfinite(fx) and math.isfinite(fy)):
                continue

            color = _keypoint_color(pid)
            r = 5
            if state == "occluded":
                # Hollow ring marker for occluded keypoints
                draw.ellipse([fx - r - 1, fy - r - 1, fx + r + 1, fy + r + 1], outline=(255, 255, 255), width=2)
                draw.ellipse([fx - r, fy - r, fx + r, fy + r], outline=color, width=2)
            else:
                # Solid filled circle with crisp white rim for visible keypoints
                draw.ellipse([fx - r - 1, fy - r - 1, fx + r + 1, fy + r + 1], fill=(255, 255, 255))
                draw.ellipse([fx - r + 1, fy - r + 1, fx + r - 1, fy + r - 1], fill=color)

            draw.text((fx + 6, fy - 7), str(pid), fill=(255, 255, 255), font=font)

        # Pose label pill near first valid point
        valid_pts = [
            (float(p["x"]), float(p["y"]))
            for p in pts_by_id.values()
            if p.get("state") != "outside" and p.get("x") is not None and p.get("y") is not None
        ]
        if valid_pts:
            min_x = min(p[0] for p in valid_pts)
            min_y = min(p[1] for p in valid_pts)
            seat = pose.get("seat") or "?"
            scope = pose.get("scope") or ""
            short_id = str(pose.get("annotation_uid", "")).split("-")[-1]
            label = f"{short_id} | pose | {seat}" + (f" | {scope}" if scope else "")
            _draw_badge(draw, min_x, min_y, label, (15, 23, 42), canvas.width, canvas.height, font)

    return canvas


def _should_crop_box(box: dict[str, Any], box_issues: list[dict[str, Any]], thresholds: dict[str, Any]) -> bool:
    if box_issues:
        return True
    label = box.get("label")
    if label == "person":
        if box.get("age") == "child" or box.get("belt") in {"fastened", "unknown"} or box.get("can_review") is True:
            return True
    if label == "child_seat":
        return True
    if label == "item":
        coords = _finite_bbox(box.get("bbox"))
        if coords is not None:
            short_s = min(coords[2] - coords[0], coords[3] - coords[1])
            min_bar = float(thresholds.get("item_min_short_side_px", 20))
            if short_s < min_bar * 2.5:
                return True
    return False


def _generate_crop(
    image: Image.Image,
    box: dict[str, Any],
    box_issues: list[dict[str, Any]],
    *,
    enhance_dark: bool = False,
    pad_ratio: float = 0.25,
    min_output_side: int = 180,
) -> Image.Image | None:
    coords = _finite_bbox(box.get("bbox"))
    if coords is None:
        return None
    x1, y1, x2, y2 = coords
    w, h = x2 - x1, y2 - y1
    pad_x = max(12.0, w * pad_ratio)
    pad_y = max(12.0, h * pad_ratio)

    cx1 = max(0, int(math.floor(x1 - pad_x)))
    cy1 = max(0, int(math.floor(y1 - pad_y)))
    cx2 = min(image.width, int(math.ceil(x2 + pad_x)))
    cy2 = min(image.height, int(math.ceil(y2 + pad_y)))
    if cx2 <= cx1 or cy2 <= cy1:
        return None

    base = enhance_dark_image(image) if enhance_dark else image.convert("RGB")
    crop = base.crop((cx1, cy1, cx2, cy2))

    # Draw box relative to crop
    draw = ImageDraw.Draw(crop)
    top_sev = None
    if any(i.get("severity") == "ERROR" for i in box_issues):
        top_sev = "ERROR"
    elif any(i.get("severity") == "REVIEW" for i in box_issues):
        top_sev = "REVIEW"
    color = SEVERITY_COLORS[top_sev] if top_sev else CLASS_COLORS.get(box.get("label", ""), DEFAULT_CLASS_COLOR)
    draw.rectangle([x1 - cx1, y1 - cy1, x2 - cx1, y2 - cy1], outline=color, width=2)

    # Upscale tiny crops so reviewers can inspect belt/small items clearly
    short_crop = min(crop.width, crop.height)
    if short_crop < min_output_side and short_crop > 0:
        scale = min(4.0, min_output_side / short_crop)
        crop = crop.resize((int(crop.width * scale), int(crop.height * scale)), Image.Resampling.BICUBIC)

    return crop


def _resolve_image_file(images_dir: Path, file_name: str) -> Path | None:
    direct = images_dir / file_name
    if direct.is_file():
        return direct
    candidate = images_dir / Path(file_name).name
    if candidate.is_file():
        return candidate
    return None


def generate_visuals(
    payload: dict[str, Any],
    images_dir: str | Path,
    out_dir: str | Path,
    context: dict[str, Any],
    issues: list[dict[str, Any]] | None = None,
    *,
    enhance_dark: bool = False,
) -> dict[str, Any]:
    """Generate OMS overlays, Pose 17 overlays, and inspection crops; write visuals_manifest.json."""
    img_root = Path(images_dir)
    dest = Path(out_dir)
    overlays_dir = dest / "overlays"
    poses_dir = dest / "poses"
    crops_dir = dest / "crops"
    overlays_dir.mkdir(parents=True, exist_ok=True)
    poses_dir.mkdir(parents=True, exist_ok=True)
    crops_dir.mkdir(parents=True, exist_ok=True)

    seat_map = context.get("seat_map")
    pose_schema = context.get("pose_schema") or {}
    thresholds = context.get("thresholds") or {}

    boxes_by_img: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for box in payload.get("boxes", []):
        boxes_by_img[box["image_uid"]].append(box)

    poses_by_img: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for pose in payload.get("poses", []):
        poses_by_img[pose["image_uid"]].append(pose)

    issues_by_ann: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for issue in issues or []:
        for uid in issue.get("annotation_uids") or []:
            issues_by_ann[uid].append(issue)

    manifest_items: dict[str, Any] = {
        "enhance_dark": enhance_dark,
        "overlays": [],
        "poses": [],
        "crops": [],
        "missing_images": [],
    }

    for img_meta in payload.get("images", []):
        uid = img_meta["image_uid"]
        file_name = img_meta["file_name"]
        stem = Path(file_name).stem
        img_path = _resolve_image_file(img_root, file_name)
        if img_path is None:
            manifest_items["missing_images"].append(file_name)
            continue

        with Image.open(img_path) as raw_img:
            img_boxes = boxes_by_img.get(uid, [])
            img_poses = poses_by_img.get(uid, [])

            # 1. OMS overlay
            oms_img = render_oms_overlay(
                raw_img, img_boxes, issues_by_uid=issues_by_ann, seat_map=seat_map, enhance_dark=enhance_dark
            )
            oms_out = overlays_dir / f"{stem}_oms.png"
            oms_img.save(oms_out)
            manifest_items["overlays"].append(
                {
                    "image_uid": uid,
                    "file_name": file_name,
                    "path": str(oms_out.relative_to(dest).as_posix()),
                    "n_boxes": len(img_boxes),
                    "n_errors": sum(
                        1 for b in img_boxes for i in issues_by_ann.get(b["annotation_uid"], []) if i.get("severity") == "ERROR"
                    ),
                    "n_reviews": sum(
                        1 for b in img_boxes for i in issues_by_ann.get(b["annotation_uid"], []) if i.get("severity") == "REVIEW"
                    ),
                }
            )

            # 2. Pose overlay (only for images with poses)
            if img_poses:
                pose_img = render_pose_overlay(raw_img, img_poses, pose_schema, enhance_dark=enhance_dark)
                pose_out = poses_dir / f"{stem}_pose.png"
                pose_img.save(pose_out)
                manifest_items["poses"].append(
                    {
                        "image_uid": uid,
                        "file_name": file_name,
                        "path": str(pose_out.relative_to(dest).as_posix()),
                        "n_poses": len(img_poses),
                    }
                )

            # 3. Zoomed crops for belt / child / small-item / flagged objects
            for box in img_boxes:
                b_issues = issues_by_ann.get(box["annotation_uid"], [])
                if not _should_crop_box(box, b_issues, thresholds):
                    continue
                crop_img = _generate_crop(raw_img, box, b_issues, enhance_dark=enhance_dark)
                if crop_img is None:
                    continue
                crop_name = f"{stem}_{box['annotation_uid']}_{box['label']}.png"
                crop_out = crops_dir / crop_name
                crop_img.save(crop_out)
                manifest_items["crops"].append(
                    {
                        "image_uid": uid,
                        "file_name": file_name,
                        "annotation_uid": box["annotation_uid"],
                        "label": box["label"],
                        "seat": box.get("seat"),
                        "age": box.get("age"),
                        "belt": box.get("belt"),
                        "path": str(crop_out.relative_to(dest).as_posix()),
                        "issues": [i.get("rule_id") for i in b_issues],
                    }
                )

    (dest / "visuals_manifest.json").write_text(
        json.dumps(manifest_items, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return manifest_items


def generate_compare_sheets(
    before_payload: dict[str, Any],
    after_payload: dict[str, Any],
    images_dir: str | Path,
    out_dir: str | Path,
    context: dict[str, Any],
    before_issues: list[dict[str, Any]] | None = None,
    after_issues: list[dict[str, Any]] | None = None,
    *,
    enhance_dark: bool = False,
) -> list[dict[str, Any]]:
    """Generate side-by-side BEFORE vs AFTER contact sheets for every shared image."""
    img_root = Path(images_dir)
    dest = Path(out_dir) / "compare_sheets"
    dest.mkdir(parents=True, exist_ok=True)

    seat_map = context.get("seat_map")
    font_hdr = _load_font(15)

    before_boxes_by_img: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for b in before_payload.get("boxes", []):
        before_boxes_by_img[b["image_uid"]].append(b)

    after_boxes_by_img: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for b in after_payload.get("boxes", []):
        after_boxes_by_img[b["image_uid"]].append(b)

    before_iss_by_ann: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for i in before_issues or []:
        for uid in i.get("annotation_uids") or []:
            before_iss_by_ann[uid].append(i)

    after_iss_by_ann: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for i in after_issues or []:
        for uid in i.get("annotation_uids") or []:
            after_iss_by_ann[uid].append(i)

    all_images: dict[str, dict[str, Any]] = {}
    for img in before_payload.get("images", []):
        all_images[img["image_uid"]] = img
    for img in after_payload.get("images", []):
        all_images.setdefault(img["image_uid"], img)

    sheets: list[dict[str, Any]] = []
    for uid, img_meta in sorted(all_images.items(), key=lambda kv: kv[1].get("file_name", "")):
        file_name = img_meta["file_name"]
        img_path = _resolve_image_file(img_root, file_name)
        if img_path is None:
            continue

        with Image.open(img_path) as raw_img:
            b_boxes = before_boxes_by_img.get(uid, [])
            a_boxes = after_boxes_by_img.get(uid, [])
            left = render_oms_overlay(
                raw_img, b_boxes, issues_by_uid=before_iss_by_ann, seat_map=seat_map, enhance_dark=enhance_dark
            )
            right = render_oms_overlay(
                raw_img, a_boxes, issues_by_uid=after_iss_by_ann, seat_map=seat_map, enhance_dark=enhance_dark
            )

            header_h = 36
            gap = 12
            sheet_w = left.width + right.width + gap
            sheet_h = max(left.height, right.height) + header_h
            sheet = Image.new("RGB", (sheet_w, sheet_h), color=(241, 245, 249))
            draw = ImageDraw.Draw(sheet)

            # Header bar
            draw.rectangle([0, 0, left.width, header_h], fill=(30, 41, 59))
            draw.rectangle([left.width + gap, 0, sheet_w, header_h], fill=(15, 118, 110))
            draw.text((12, 9), f"BEFORE | {file_name} | boxes={len(b_boxes)}", fill=(255, 255, 255), font=font_hdr)
            draw.text(
                (left.width + gap + 12, 9),
                f"AFTER | {file_name} | boxes={len(a_boxes)}",
                fill=(255, 255, 255),
                font=font_hdr,
            )

            sheet.paste(left, (0, header_h))
            sheet.paste(right, (left.width + gap, header_h))

            out_path = dest / f"{Path(file_name).stem}_before_after.png"
            sheet.save(out_path)
            sheets.append(
                {
                    "image_uid": uid,
                    "file_name": file_name,
                    "path": str(out_path.relative_to(Path(out_dir)).as_posix()),
                    "before_boxes": len(b_boxes),
                    "after_boxes": len(a_boxes),
                }
            )

    return sheets
