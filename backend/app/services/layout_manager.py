from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from pydantic import BaseModel, Field

from app.models.schemas import AnnotationItem, AnnotationPlan, AnnotationType, Position
from app.services.handwriting import render_text_bitmap


@dataclass(frozen=True)
class BBox:
    """Axis-aligned pixel bounding box."""

    x: int
    y: int
    width: int
    height: int

    @property
    def x2(self) -> int:
        return self.x + self.width

    @property
    def y2(self) -> int:
        return self.y + self.height

    def padded(self, pad_x: int, pad_y: Optional[int] = None) -> "BBox":
        py = pad_x if pad_y is None else pad_y
        return BBox(
            x=self.x - pad_x,
            y=self.y - py,
            width=self.width + 2 * pad_x,
            height=self.height + 2 * py,
        )

    def intersects(self, other: "BBox") -> bool:
        return not (
            self.x2 <= other.x
            or other.x2 <= self.x
            or self.y2 <= other.y
            or other.y2 <= self.y
        )


class SafeZone(BaseModel):
    """Normalized [0..1] rectangular region on the canvas."""

    name: str
    x: float = Field(..., ge=0.0, le=1.0)
    y: float = Field(..., ge=0.0, le=1.0)
    width: float = Field(..., gt=0.0, le=1.0)
    height: float = Field(..., gt=0.0, le=1.0)

    def to_bbox(self, canvas_w: int, canvas_h: int) -> BBox:
        return BBox(
            x=int(round(self.x * canvas_w)),
            y=int(round(self.y * canvas_h)),
            width=max(1, int(round(self.width * canvas_w))),
            height=max(1, int(round(self.height * canvas_h))),
        )


class LayoutConfig(BaseModel):
    canvas_width: int
    canvas_height: int
    source_width: int
    source_height: int
    expanded_board: bool = False
    is_dark_board: bool
    primary_ink: str
    accent_ink: str
    formula_ink: str
    highlight_color: str = "#FFFF00"
    protection_zones: list[SafeZone] = Field(default_factory=list)
    safe_zones: list[SafeZone] = Field(default_factory=list)


def _merge_boxes(boxes: list[BBox], gap: int = 14) -> list[BBox]:
    """Merge nearby or overlapping bounding boxes into clean protection regions."""
    if not boxes:
        return []
    merged = list(boxes)
    changed = True
    while changed:
        changed = False
        out: list[BBox] = []
        used = [False] * len(merged)
        for i in range(len(merged)):
            if used[i]:
                continue
            cur = merged[i]
            used[i] = True
            for j in range(i + 1, len(merged)):
                if used[j]:
                    continue
                if cur.padded(gap).intersects(merged[j]):
                    nx1 = min(cur.x, merged[j].x)
                    ny1 = min(cur.y, merged[j].y)
                    nx2 = max(cur.x2, merged[j].x2)
                    ny2 = max(cur.y2, merged[j].y2)
                    cur = BBox(nx1, ny1, nx2 - nx1, ny2 - ny1)
                    used[j] = True
                    changed = True
            out.append(cur)
        merged = out
    return merged


def analyze_layout(image_path: str | Path) -> LayoutConfig:
    """Detect existing question/diagram regions and compute normalized safe solution zones."""
    img = cv2.imread(str(image_path))
    if img is None:
        raise ValueError(f"Could not read background image: {image_path}")

    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    bg_luma = float(np.median(gray))
    is_dark_board = bg_luma < 128.0

    # High-contrast foreground ink mask (ignores faint background watermarks)
    diff = np.abs(gray.astype(np.float32) - bg_luma)
    fg_threshold = 42.0 if not is_dark_board else 28.0
    fg_mask = (diff > fg_threshold).astype(np.uint8) * 255

    # Ignore thin outer border frames (within 2% of edges)
    bx_trim = max(4, int(w * 0.02))
    by_trim = max(4, int(h * 0.02))
    fg_mask[:by_trim, :] = 0
    fg_mask[-by_trim:, :] = 0
    fg_mask[:, :bx_trim] = 0
    fg_mask[:, -bx_trim:] = 0

    kx = max(12, int(w * 0.018))
    ky = max(6, int(h * 0.014))
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kx, ky))
    dilated = cv2.dilate(fg_mask, kernel, iterations=2)

    num_labels, _labels, stats, _centroids = cv2.connectedComponentsWithStats(dilated)
    raw_boxes: list[BBox] = []
    min_area = max(80, int(w * h * 0.0003))
    for lbl in range(1, num_labels):
        x, y, bw, bh, area = stats[lbl]
        if area < min_area:
            continue
        # Ignore full-canvas decorative border frames
        if bw > w * 0.85 and bh > h * 0.85:
            continue
        raw_boxes.append(BBox(int(x), int(y), int(bw), int(bh)))

    merged = _merge_boxes(raw_boxes, gap=max(8, int(min(w, h) * 0.018)))

    pad_px = max(10, int(min(w, h) * 0.02))
    protection_zones: list[SafeZone] = []
    for idx, b in enumerate(merged):
        pb = b.padded(pad_px)
        cx1 = max(0, pb.x)
        cy1 = max(0, pb.y)
        cx2 = min(w, pb.x2)
        cy2 = min(h, pb.y2)
        is_top = cy1 < int(h * 0.22) and bw_ratio(cx2 - cx1, w) > 0.35
        name = f"question_area_{idx+1}" if is_top else f"diagram_area_{idx+1}"
        protection_zones.append(
            SafeZone(
                name=name,
                x=round(cx1 / w, 4),
                y=round(cy1 / h, 4),
                width=round(max(1, cx2 - cx1) / w, 4),
                height=round(max(1, cy2 - cy1) / h, 4),
            )
        )

    # Top question bottom boundary
    q_bottom = 0.18
    for pz in protection_zones:
        if pz.name.startswith("question_area") and (pz.y + pz.height) < 0.38:
            q_bottom = max(q_bottom, pz.y + pz.height + 0.02)
    q_bottom = min(0.42, q_bottom)

    # Candidate solution areas in normalized coordinates
    candidates = [
        SafeZone(name="solution_right_wide", x=0.25, y=q_bottom, width=0.72, height=max(0.25, 0.95 - q_bottom)),
        SafeZone(name="solution_right", x=0.50, y=q_bottom, width=0.46, height=max(0.25, 0.95 - q_bottom)),
        SafeZone(name="solution_left", x=0.04, y=q_bottom, width=0.44, height=max(0.25, 0.95 - q_bottom)),
        SafeZone(name="solution_bottom", x=0.04, y=max(q_bottom, 0.58), width=0.92, height=max(0.20, 0.95 - max(q_bottom, 0.58))),
    ]

    prot_bboxes = [pz.to_bbox(w, h) for pz in protection_zones]
    scored_zones: list[tuple[float, SafeZone]] = []

    for cand in candidates:
        cb = cand.to_bbox(w, h)
        overlap_area = 0
        for pb in prot_bboxes:
            ix1 = max(cb.x, pb.x)
            iy1 = max(cb.y, pb.y)
            ix2 = min(cb.x2, pb.x2)
            iy2 = min(cb.y2, pb.y2)
            if ix2 > ix1 and iy2 > iy1:
                overlap_area += (ix2 - ix1) * (iy2 - iy1)

        total_area = max(1, cb.width * cb.height)
        free_ratio = max(0.0, 1.0 - (overlap_area / total_area))
        if free_ratio > 0.92:
            score = free_ratio * total_area * 2.5
        else:
            score = free_ratio * total_area * 0.4
        if free_ratio > 0.30:
            scored_zones.append((score, cand))

    scored_zones.sort(key=lambda t: t[0], reverse=True)

    # Check if any zone inside the original image has enough collision-free space
    has_clean_zone = False
    for _score, z in scored_zones:
        zb = z.to_bbox(w, h)
        if zb.width >= 280 and zb.height >= 180:
            # Verify actual overlap with protection zones
            overlap = 0
            for pb in prot_bboxes:
                ix1, iy1 = max(zb.x, pb.x), max(zb.y, pb.y)
                ix2, iy2 = min(zb.x2, pb.x2), min(zb.y2, pb.y2)
                if ix2 > ix1 and iy2 > iy1:
                    overlap += (ix2 - ix1) * (iy2 - iy1)
            if (1.0 - overlap / max(1, zb.width * zb.height)) >= 0.80:
                has_clean_zone = True
                break

    # If the uploaded image is tightly cropped / crowded (e.g. 866x170),
    # expand into a 16:9 whiteboard with the question at the top and a clean solution area below.
    if not has_clean_zone:
        virt_w = max(w, 1280)
        virt_h = max(h + 360, int(round(virt_w * 9 / 16)))
        scale = min(virt_w / float(w), (virt_h * 0.44) / float(h))
        placed_h = int(round(h * scale))
        q_frac = round(min(0.48, (placed_h + 16) / float(virt_h)), 4)
        return LayoutConfig(
            canvas_width=virt_w,
            canvas_height=virt_h,
            source_width=w,
            source_height=h,
            expanded_board=True,
            is_dark_board=is_dark_board,
            primary_ink="#FFFFFF" if is_dark_board else "#111827",
            accent_ink="#38BDF8" if is_dark_board else "#1D4ED8",
            formula_ink="#4ADE80" if is_dark_board else "#047857",
            highlight_color="#FFFF00",
            protection_zones=[
                SafeZone(name="question_area_top", x=0.0, y=0.0, width=1.0, height=q_frac)
            ],
            safe_zones=[
                SafeZone(
                    name="solution_expanded",
                    x=0.04,
                    y=round(q_frac + 0.02, 4),
                    width=0.92,
                    height=round(max(0.35, 0.96 - (q_frac + 0.02)), 4),
                )
            ],
        )

    safe_zones = [z for _, z in scored_zones]

    return LayoutConfig(
        canvas_width=w,
        canvas_height=h,
        source_width=w,
        source_height=h,
        expanded_board=False,
        is_dark_board=is_dark_board,
        primary_ink="#FFFFFF" if is_dark_board else "#111827",
        accent_ink="#38BDF8" if is_dark_board else "#1D4ED8",
        formula_ink="#4ADE80" if is_dark_board else "#047857",
        highlight_color="#FFFF00",
        protection_zones=protection_zones,
        safe_zones=safe_zones,
    )


def bw_ratio(bw: int, w: int) -> float:
    return float(bw) / float(max(1, w))


def measure_annotation_bbox(ann: AnnotationItem) -> BBox:
    """Compute exact pixel bounding box for any annotation using Pillow/geometry."""
    if ann.type in {AnnotationType.handwriting, AnnotationType.text}:
        if not ann.content.strip():
            return BBox(ann.position.x, ann.position.y, 40, ann.font_size)
        style = "text" if ann.type == AnnotationType.text else "handwriting"
        bitmap = render_text_bitmap(ann.content, ann.font_size, ann.color, style=style)
        bh, bw = bitmap.shape[:2]
        return BBox(ann.position.x, ann.position.y, max(12, bw), max(12, bh))

    if ann.type in {AnnotationType.highlight, AnnotationType.circle, AnnotationType.diagram}:
        w = ann.size.width if ann.size else 160
        h = ann.size.height if ann.size else 48
        if ann.type == AnnotationType.circle:
            return BBox(ann.position.x - w // 2, ann.position.y - h // 2, w, h)
        return BBox(ann.position.x, ann.position.y, w, h)

    if ann.type in {AnnotationType.arrow, AnnotationType.line}:
        x1, y1 = ann.position.x, ann.position.y
        x2 = ann.end_position.x if ann.end_position else x1 + 120
        y2 = ann.end_position.y if ann.end_position else y1
        pad = max(8, ann.stroke_width * 2)
        return BBox(
            min(x1, x2) - pad,
            min(y1, y2) - pad,
            abs(x2 - x1) + 2 * pad,
            abs(y2 - y1) + 2 * pad,
        )

    return BBox(ann.position.x, ann.position.y, 80, 40)


def check_collision(
    new_bbox: BBox,
    existing_bboxes: list[BBox],
    min_spacing: int = 10,
    canvas_w: Optional[int] = None,
    canvas_h: Optional[int] = None,
    margin: int = 10,
) -> bool:
    """Return True if `new_bbox` collides with `existing_bboxes` or exits canvas bounds."""
    if canvas_w is not None and canvas_h is not None:
        if (
            new_bbox.x < margin
            or new_bbox.y < margin
            or new_bbox.x2 > canvas_w - margin
            or new_bbox.y2 > canvas_h - margin
        ):
            return True

    expanded = new_bbox.padded(min_spacing // 2, min_spacing // 2)
    for eb in existing_bboxes:
        if expanded.intersects(eb):
            return True
    return False


def _wrap_text_to_width(content: str, font_size: int, max_width: int, style: str) -> list[str]:
    """Wrap text into multiple lines so each line fits within `max_width`."""
    words = content.split()
    if not words:
        return [content]
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        candidate = f"{cur} {w}"
        bmp = render_text_bitmap(candidate, font_size, "#FFFFFF", style=style)
        if bmp.shape[1] <= max_width:
            cur = candidate
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def find_available_position(
    annotation: AnnotationItem,
    safe_zones: list[SafeZone],
    existing_bboxes: list[BBox],
    canvas_w: int,
    canvas_h: int,
    min_spacing: int = 10,
    preferred_col: int = 0,
    col_min_y: Optional[dict[int, int]] = None,
) -> tuple[AnnotationItem, BBox]:
    """Find a collision-free position for `annotation` across safe zones.

    When `col_min_y` is provided, steps in a column never backfill above an
    earlier step in that same column, preserving top-to-bottom mathematical order.
    """
    style = "text" if annotation.type == AnnotationType.text else "handwriting"

    for font_scale in (1.0, 0.88, 0.78):
        cur_font = max(16, int(round(annotation.font_size * font_scale)))
        cand_ann = annotation.model_copy(update={"font_size": cur_font})

        for zone in safe_zones:
            zb = zone.to_bbox(canvas_w, canvas_h)
            col_width = (zb.width // 2 - 16) if zb.width > canvas_w * 0.55 else (zb.width - 20)

            if cand_ann.type in {AnnotationType.handwriting, AnnotationType.text} and cand_ann.content:
                bmp = render_text_bitmap(cand_ann.content, cur_font, cand_ann.color, style=style)
                if bmp.shape[1] > col_width:
                    wrapped = "\n".join(_wrap_text_to_width(cand_ann.content, cur_font, max(180, col_width), style))
                    cand_ann = cand_ann.model_copy(update={"content": wrapped})

            bbox = measure_annotation_bbox(cand_ann)
            step_y = max(10, int(cur_font * 0.45))

            col_specs: list[tuple[int, int]] = [(0, zb.x + 12)]
            if zb.width > canvas_w * 0.55:
                col_specs.append((1, zb.x + zb.width // 2 + 12))
            if preferred_col == 1 and len(col_specs) > 1:
                col_specs = [col_specs[1], col_specs[0]]

            for col_idx, cx in col_specs:
                min_cy = zb.y + 6
                if col_min_y is not None and col_idx in col_min_y:
                    min_cy = max(min_cy, col_min_y[col_idx])
                cy = min_cy
                while cy + bbox.height <= zb.y2:
                    test_ann = cand_ann.model_copy(update={"position": Position(x=cx, y=cy)})
                    test_bbox = measure_annotation_bbox(test_ann)
                    if not check_collision(test_bbox, existing_bboxes, min_spacing, canvas_w, canvas_h):
                        if col_min_y is not None:
                            col_min_y[col_idx] = test_bbox.y2 + min_spacing
                        return test_ann, test_bbox
                    cy += step_y

    fb_zone = safe_zones[0].to_bbox(canvas_w, canvas_h)
    next_y = fb_zone.y + 8
    for eb in existing_bboxes:
        if eb.x < fb_zone.x2 and eb.x2 > fb_zone.x:
            next_y = max(next_y, eb.y2 + min_spacing)
    next_y = min(canvas_h - 44, next_y)
    fallback = annotation.model_copy(
        update={
            "font_size": max(16, int(annotation.font_size * 0.75)),
            "position": Position(
                x=max(12, min(canvas_w - 220, fb_zone.x + 12)),
                y=max(12, next_y),
            ),
        }
    )
    return fallback, measure_annotation_bbox(fallback)


def validate_annotation_layout(
    plan: AnnotationPlan,
    protection_zones: Optional[list[SafeZone]] = None,
) -> list[str]:
    """Validate an AnnotationPlan for overlaps, boundary violations, duplicate IDs, and bad timestamps."""
    warnings: list[str] = []
    seen_ids: set[str] = set()
    placed: list[tuple[str, BBox]] = []
    prot_bboxes = [
        pz.to_bbox(plan.image_width, plan.image_height)
        for pz in (protection_zones or [])
    ]

    for ann in plan.annotations:
        if ann.id in seen_ids:
            warnings.append(f"Duplicate annotation ID: {ann.id}")
        seen_ids.add(ann.id)

        if ann.start_time < 0 or ann.end_time <= ann.start_time:
            warnings.append(f"Invalid timestamps on {ann.id}: {ann.start_time}-{ann.end_time}")

        if ann.type == AnnotationType.highlight:
            continue

        bb = measure_annotation_bbox(ann)
        if bb.x < 0 or bb.y < 0 or bb.x2 > plan.image_width or bb.y2 > plan.image_height:
            warnings.append(f"Out of canvas bounds on {ann.id}: {bb}")

        for pb in prot_bboxes:
            if bb.intersects(pb):
                warnings.append(f"Annotation {ann.id} ('{ann.content}') overlaps protected region {pb}")

        for prev_id, prev_bb in placed:
            if bb.intersects(prev_bb):
                warnings.append(f"Annotation {ann.id} overlaps {prev_id}")
        placed.append((ann.id, bb))

    return warnings
