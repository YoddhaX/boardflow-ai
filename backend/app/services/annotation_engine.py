from __future__ import annotations

import math
import cv2
import numpy as np

from app.models.schemas import AnnotationItem, AnnotationPlan, AnnotationType, Position, Size
from app.services.handwriting import composite_handwriting, hex_to_rgb
from app.services.layout_manager import measure_annotation_bbox


def _ease_out_cubic(p: float) -> float:
    p = max(0.0, min(1.0, p))
    return 1.0 - (1.0 - p) ** 3


def _scale_annotation(ann: AnnotationItem, scale_x: float, scale_y: float) -> AnnotationItem:
    return ann.model_copy(
        update={
            "position": Position(
                x=int(round(ann.position.x * scale_x)),
                y=int(round(ann.position.y * scale_y)),
            ),
            "end_position": (
                Position(
                    x=int(round(ann.end_position.x * scale_x)),
                    y=int(round(ann.end_position.y * scale_y)),
                )
                if ann.end_position
                else None
            ),
            "size": (
                Size(
                    width=max(4, int(round(ann.size.width * scale_x))),
                    height=max(4, int(round(ann.size.height * scale_y))),
                )
                if ann.size
                else None
            ),
            "font_size": max(14, int(round(ann.font_size * scale_y))),
            "stroke_width": max(2, int(round(ann.stroke_width * scale_y))),
        }
    )


def _draw_highlight(frame_rgb: np.ndarray, ann: AnnotationItem, progress: float) -> None:
    if progress <= 0.0:
        return
    fh, fw = frame_rgb.shape[:2]
    w = ann.size.width if ann.size else max(120, len(ann.content) * int(ann.font_size * 0.55))
    h = ann.size.height if ann.size else int(ann.font_size * 1.25)

    x1 = max(0, ann.position.x)
    y1 = max(0, ann.position.y)
    x2 = min(fw, x1 + int(w * _ease_out_cubic(progress)))
    y2 = min(fh, y1 + h)
    if x2 <= x1 or y2 <= y1:
        return

    rgb = np.array(hex_to_rgb(ann.color), dtype=np.float32)
    alpha = 0.28
    roi = frame_rgb[y1:y2, x1:x2].astype(np.float32)
    frame_rgb[y1:y2, x1:x2] = (rgb * alpha + roi * (1.0 - alpha)).astype(np.uint8)


def _draw_circle(frame_rgb: np.ndarray, ann: AnnotationItem, progress: float) -> None:
    if progress <= 0.0:
        return
    cx, cy = ann.position.x, ann.position.y
    rx = (ann.size.width // 2) if ann.size else 70
    ry = (ann.size.height // 2) if ann.size else 32
    end_angle = int(360 * _ease_out_cubic(progress))
    rgb = hex_to_rgb(ann.color)
    cv2.ellipse(
        frame_rgb,
        (cx, cy),
        (max(8, rx), max(8, ry)),
        0,
        0,
        end_angle,
        rgb,
        ann.stroke_width,
        lineType=cv2.LINE_AA,
    )


def _draw_line_or_arrow(
    frame_rgb: np.ndarray,
    ann: AnnotationItem,
    progress: float,
    is_arrow: bool,
) -> None:
    if progress <= 0.0:
        return
    x1, y1 = ann.position.x, ann.position.y
    if ann.end_position:
        x2, y2 = ann.end_position.x, ann.end_position.y
    else:
        x2, y2 = x1 + 120, y1

    p = _ease_out_cubic(progress)
    cur_x = int(x1 + (x2 - x1) * p)
    cur_y = int(y1 + (y2 - y1) * p)
    rgb = hex_to_rgb(ann.color)

    if is_arrow and p > 0.15:
        cv2.arrowedLine(
            frame_rgb,
            (x1, y1),
            (cur_x, cur_y),
            rgb,
            ann.stroke_width,
            line_type=cv2.LINE_AA,
            tipLength=0.18,
        )
    else:
        cv2.line(frame_rgb, (x1, y1), (cur_x, cur_y), rgb, ann.stroke_width, lineType=cv2.LINE_AA)


def _draw_diagram(frame_rgb: np.ndarray, ann: AnnotationItem, progress: float) -> None:
    if progress <= 0.0:
        return
    x, y = ann.position.x, ann.position.y
    w = ann.size.width if ann.size else 180
    h = ann.size.height if ann.size else 120
    rgb = hex_to_rgb(ann.color)
    p = _ease_out_cubic(progress)

    if "triangle" in ann.content.lower():
        pts = [(x, y + h), (x + w, y + h), (x + w // 2, y), (x, y + h)]
        seg_p = p * 3.0
        for i in range(3):
            local_p = max(0.0, min(1.0, seg_p - i))
            if local_p <= 0:
                continue
            p1, p2 = pts[i], pts[i + 1]
            cx = int(p1[0] + (p2[0] - p1[0]) * local_p)
            cy = int(p1[1] + (p2[1] - p1[1]) * local_p)
            cv2.line(frame_rgb, p1, (cx, cy), rgb, ann.stroke_width, lineType=cv2.LINE_AA)
    else:
        ax_p = min(1.0, p * 2.0)
        cv2.arrowedLine(
            frame_rgb,
            (x, y + h),
            (x, int(y + h - h * ax_p)),
            rgb,
            max(2, ann.stroke_width - 1),
            line_type=cv2.LINE_AA,
        )
        cv2.arrowedLine(
            frame_rgb,
            (x, y + h),
            (int(x + w * ax_p), y + h),
            rgb,
            max(2, ann.stroke_width - 1),
            line_type=cv2.LINE_AA,
        )
        if p > 0.4:
            curve_p = (p - 0.4) / 0.6
            n_pts = max(2, int(24 * curve_p))
            pts = [
                (
                    int(x + 12 + (w - 24) * (i / 23.0)),
                    int(y + h - 12 - (h - 24) * math.sin((i / 23.0) * math.pi * 0.5)),
                )
                for i in range(n_pts)
            ]
            for i in range(len(pts) - 1):
                cv2.line(frame_rgb, pts[i], pts[i + 1], (56, 189, 248), ann.stroke_width, lineType=cv2.LINE_AA)


def render_annotations_on_frame(
    base_rgb: np.ndarray,
    plan: AnnotationPlan,
    timestamp: float,
    scale_x: float = 1.0,
    scale_y: float = 1.0,
    debug_boxes: bool = False,
) -> np.ndarray:
    """Deterministically composite annotations at `timestamp` in strict 6-layer order:

    Layer 1: Original background image (base_rgb)
    Layer 2: Transparent highlights
    Layer 3: Mathematical drawings and diagrams (diagram, line, arrow)
    Layer 4: Handwritten text
    Layer 5: Labels and emphasis (text, circle)
    Layer 6: Active transitions / optional debug bounding boxes
    """
    frame = base_rgb.copy()

    active: list[tuple[AnnotationItem, float]] = []
    for ann in plan.annotations:
        if timestamp < ann.start_time:
            continue
        dur = max(0.05, ann.end_time - ann.start_time)
        progress = min(1.0, (timestamp - ann.start_time) / dur)
        active.append((_scale_annotation(ann, scale_x, scale_y), progress))

    # Layer 2: Transparent highlights
    for sann, progress in active:
        if sann.type == AnnotationType.highlight:
            _draw_highlight(frame, sann, progress)

    # Layer 3: Drawings & diagrams
    for sann, progress in active:
        if sann.type == AnnotationType.diagram:
            _draw_diagram(frame, sann, progress)
        elif sann.type == AnnotationType.arrow:
            _draw_line_or_arrow(frame, sann, progress, is_arrow=True)
        elif sann.type == AnnotationType.line:
            _draw_line_or_arrow(frame, sann, progress, is_arrow=False)

    # Layer 4: Handwritten text
    for sann, progress in active:
        if sann.type == AnnotationType.handwriting:
            composite_handwriting(
                frame,
                sann.content,
                sann.position.x,
                sann.position.y,
                sann.font_size,
                sann.color,
                progress,
                style="handwriting",
                show_pen_tip=True,
            )

    # Layer 5: Labels & emphasis
    for sann, progress in active:
        if sann.type == AnnotationType.text:
            composite_handwriting(
                frame,
                sann.content,
                sann.position.x,
                sann.position.y,
                sann.font_size,
                sann.color,
                progress,
                style="text",
                show_pen_tip=False,
            )
        elif sann.type == AnnotationType.circle:
            _draw_circle(frame, sann, progress)

    # Layer 6: Optional debug bounding boxes, IDs, timestamps, and collision warnings
    if debug_boxes:
        seen_boxes: list[tuple[str, object]] = []
        for sann, _ in active:
            bb = measure_annotation_bbox(sann)
            is_hl = sann.type == AnnotationType.highlight
            color = (250, 204, 21) if is_hl else (56, 189, 248)
            collided = False
            if not is_hl:
                for _prev_id, prev_bb in seen_boxes:
                    if bb.intersects(prev_bb):
                        collided = True
                        color = (239, 68, 68)
                        break
                seen_boxes.append((sann.id, bb))
            cv2.rectangle(frame, (bb.x, bb.y), (bb.x2, bb.y2), color, 1, lineType=cv2.LINE_AA)
            label = f"{sann.id} [{sann.start_time:.1f}-{sann.end_time:.1f}s]" + (" COLLISION!" if collided else "")
            cv2.putText(
                frame,
                label,
                (bb.x, max(14, bb.y - 4)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.38,
                color,
                1,
                cv2.LINE_AA,
            )

    return frame
