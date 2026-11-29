from __future__ import annotations

import math
from typing import Optional

from app.models.schemas import AnnotationPlan, TranscriptResult
from app.services.annotation_scheduler import schedule_annotations


def synchronize_plan(plan: AnnotationPlan) -> AnnotationPlan:
    """Validate coordinates, enforce deterministic speech-anchored timing, and clamp bounds."""
    return schedule_annotations(plan)


def validate_synchronization(
    plan: AnnotationPlan,
    transcript: Optional[TranscriptResult],
    audio_duration: float,
    fps: int = 24,
) -> dict:
    """Verify audio-annotation-frame synchronization and return a structured report."""
    issues: list[str] = []
    if audio_duration <= 0.0:
        issues.append("Audio duration must be positive.")

    first_speech = (
        min((s.start for s in transcript.segments), default=0.0)
        if transcript and transcript.segments
        else 0.0
    )

    premature_count = 0
    invalid_dur_count = 0
    sequence_errors = 0
    prev_step_start = -1.0
    seen_ids: set[str] = set()

    for ann in plan.annotations:
        if ann.end_time <= ann.start_time:
            invalid_dur_count += 1
        if ann.start_time < max(0.0, first_speech - 0.15):
            premature_count += 1
        if ann.depends_on and ann.depends_on not in seen_ids:
            sequence_errors += 1
        if ann.type.value in {"handwriting", "text"}:
            if ann.start_time < prev_step_start - 0.001:
                sequence_errors += 1
            prev_step_start = ann.start_time
        seen_ids.add(ann.id)

    if premature_count > 0:
        issues.append(f"{premature_count} annotation(s) start before first speech at {first_speech:.2f}s.")
    if invalid_dur_count > 0:
        issues.append(f"{invalid_dur_count} annotation(s) have invalid drawing duration.")
    if sequence_errors > 0:
        issues.append(f"{sequence_errors} step dependency or sequence ordering violation(s) detected.")

    total_frames = max(1, int(math.ceil(max(1.0, plan.duration) * fps)))
    video_duration = round(total_frames / float(fps), 3)

    return {
        "valid": len(issues) == 0,
        "issues": issues,
        "audio_duration": round(audio_duration, 3),
        "video_duration": video_duration,
        "fps": fps,
        "total_frames": total_frames,
        "annotation_count": len(plan.annotations),
        "first_speech_start": round(first_speech, 3),
        "audio_offset_sec": 0.0,
    }
