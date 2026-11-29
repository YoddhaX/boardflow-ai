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
        return round(max(0.55, min(2.4, 0.35 + chars * 0.05)), 3)
    if ann.type == AnnotationType.diagram:
        return 1.1
    return 0.55


def schedule_annotations(plan: AnnotationPlan) -> AnnotationPlan:
    """Sort by logical sequence first, deduplicate, and enforce monotonic step timing."""
    w, h = plan.image_width, plan.image_height
    max_dur = max(1.0, plan.duration)

    def _sort_key(a: AnnotationItem) -> tuple:
        seq = a.sequence_number if a.sequence_number is not None else (a.step_number if a.step_number is not None else 999999)
        return (seq, _LAYER_ORDER.get(a.type, 9), a.start_time, a.id)

    seen_text: set[tuple[str, str]] = set()
    deduped: list[AnnotationItem] = []
    for item in sorted(plan.annotations, key=_sort_key):
        key = (item.type.value, item.content.strip())
        if item.type in {AnnotationType.handwriting, AnnotationType.text, AnnotationType.highlight} and item.content.strip():
            if key in seen_text:
                continue
            seen_text.add(key)
        deduped.append(item)

    scheduled: list[AnnotationItem] = []
    last_text_idx: int | None = None

    for item in deduped:
        start = max(0.0, min(item.start_time, max_dur - 0.25))
        is_text = item.type in {AnnotationType.handwriting, AnnotationType.text}

        if is_text and last_text_idx is not None:
            prev = scheduled[last_text_idx]
            # Never allow a later step to start before an earlier step
            if start < prev.start_time + 0.28:
                start = min(max_dur - 0.25, prev.start_time + 0.28)
            if start < prev.end_time:
                scheduled[last_text_idx] = prev.model_copy(
                    update={"end_time": round(max(prev.start_time + 0.22, start - 0.04), 3)}
                )

        natural_dur = calculate_drawing_duration(item)
        requested_dur = max(0.35, item.end_time - item.start_time)
        dur = min(max(requested_dur, natural_dur * 0.7), natural_dur * 1.25)
        end = min(max_dur, start + dur)
        if end <= start:
            end = min(max_dur, start + 0.22)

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
            last_text_idx = len(scheduled) - 1

    return AnnotationPlan(
        annotations=scheduled,
        image_width=w,
        image_height=h,
        duration=max_dur,
    )
