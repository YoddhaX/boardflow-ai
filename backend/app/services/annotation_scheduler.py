from __future__ import annotations

from app.models.schemas import AnnotationItem, AnnotationPlan, AnnotationType, Position


_LAYER_ORDER = {
    AnnotationType.text: 0,
    AnnotationType.handwriting: 1,
    AnnotationType.diagram: 2,
    AnnotationType.arrow: 3,
    AnnotationType.line: 3,
    AnnotationType.highlight: 4,
    AnnotationType.circle: 5,
}


def calculate_drawing_duration(ann: AnnotationItem) -> float:
    """Compute natural writing/drawing duration based on content length and type."""
    if ann.type in {AnnotationType.handwriting, AnnotationType.text}:
        chars = len(ann.content.strip())
        return round(max(0.75, min(3.0, 0.45 + chars * 0.06)), 3)
    if ann.type == AnnotationType.diagram:
        return 1.2
    return 0.65


def schedule_annotations(plan: AnnotationPlan) -> AnnotationPlan:
    """Sort, deduplicate, and synchronize annotations sequentially without overlaps."""
    w, h = plan.image_width, plan.image_height
    max_dur = max(1.0, plan.duration)

    # Deduplicate identical content + type pairs while preserving earliest occurrence
    seen_text: set[tuple[str, str]] = set()
    deduped: list[AnnotationItem] = []
    for item in sorted(
        plan.annotations,
        key=lambda a: (a.start_time, _LAYER_ORDER.get(a.type, 9), a.id),
    ):
        key = (item.type.value, item.content.strip().lower())
        if item.type in {AnnotationType.handwriting, AnnotationType.text, AnnotationType.highlight} and item.content.strip():
            if key in seen_text:
                continue
            seen_text.add(key)
        deduped.append(item)

    scheduled: list[AnnotationItem] = []
    prev_text_end = 0.0

    for item in deduped:
        start = max(0.0, min(item.start_time, max_dur - 0.3))
        is_text = item.type in {AnnotationType.handwriting, AnnotationType.text}

        # Prevent simultaneous handwriting lines; wait until previous line finishes
        if is_text and start < prev_text_end:
            start = min(max_dur - 0.3, prev_text_end + 0.05)

        natural_dur = calculate_drawing_duration(item)
        requested_dur = max(0.5, item.end_time - item.start_time)
        dur = min(max(requested_dur, natural_dur * 0.75), natural_dur * 1.4)
        end = min(max_dur, start + dur)
        if end <= start:
            end = min(max_dur, start + 0.25)

        px = max(8, min(w - 24, item.position.x))
        py = max(8, min(h - 24, item.position.y))
        end_pos = item.end_position
        if end_pos is not None:
            end_pos = Position(
                x=max(8, min(w - 8, end_pos.x)),
                y=max(8, min(h - 8, end_pos.y)),
            )

        scheduled.append(
            item.model_copy(
                update={
                    "start_time": round(start, 3),
                    "end_time": round(end, 3),
                    "position": Position(x=px, y=py),
                    "end_position": end_pos,
                }
            )
        )
        if is_text:
            prev_text_end = end

    return AnnotationPlan(
        annotations=scheduled,
        image_width=w,
        image_height=h,
        duration=max_dur,
    )
