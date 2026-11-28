from __future__ import annotations

from app.models.schemas import AnnotationPlan
from app.services.annotation_scheduler import schedule_annotations


def synchronize_plan(plan: AnnotationPlan) -> AnnotationPlan:
    """Validate coordinates, enforce deterministic non-overlapping timing, and clamp bounds."""
    return schedule_annotations(plan)
