from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field, field_validator


class Position(BaseModel):
    x: int = Field(..., ge=0)
    y: int = Field(..., ge=0)


class Size(BaseModel):
    width: int = Field(..., gt=0)
    height: int = Field(..., gt=0)


class AnnotationType(str, Enum):
    handwriting = "handwriting"
    highlight = "highlight"
    circle = "circle"
    arrow = "arrow"
    line = "line"
    text = "text"
    diagram = "diagram"


class AnimationType(str, Enum):
    write = "write"
    draw = "draw"
    fade = "fade"
    pop = "pop"


class AnnotationItem(BaseModel):
    id: str
    step_number: Optional[int] = None
    sequence_number: Optional[int] = None
    depends_on: Optional[str] = None
    speech_text: Optional[str] = None
    start_time: float = Field(..., ge=0.0)
    end_time: float = Field(..., gt=0.0)
    type: AnnotationType
    content: str = ""
    position: Position
    end_position: Optional[Position] = None
    size: Optional[Size] = None
    color: str = "#FFFFFF"
    stroke_width: int = Field(default=3, ge=1, le=20)
    font_size: int = Field(default=34, ge=12, le=120)
    animation: AnimationType = AnimationType.write


class AnnotationPlan(BaseModel):
    annotations: list[AnnotationItem] = Field(default_factory=list)
    image_width: int = Field(..., gt=0)
    image_height: int = Field(..., gt=0)
    duration: float = Field(default=1.0, gt=0.0)

    @field_validator("duration", mode="before")
    @classmethod
    def _ensure_positive_duration(cls, v: object) -> float:
        try:
            val = float(v) if v is not None else 1.0
        except (TypeError, ValueError):
            val = 1.0
        return max(1.0, val)


class TranscriptWord(BaseModel):
    word: str
    start: float
    end: float
    probability: float = 1.0


class TranscriptSegment(BaseModel):
    id: int
    start: float
    end: float
    text: str
    words: list[TranscriptWord] = Field(default_factory=list)


class TranscriptResult(BaseModel):
    language: str = "en"
    duration: float
    full_text: str
    segments: list[TranscriptSegment] = Field(default_factory=list)


class ProjectStatus(str, Enum):
    CREATED = "CREATED"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


_LEGACY_STATUS_MAP = {
    "created": ProjectStatus.CREATED,
    "transcribed": ProjectStatus.PROCESSING,
    "planned": ProjectStatus.PROCESSING,
    "rendering": ProjectStatus.PROCESSING,
    "rendered": ProjectStatus.COMPLETED,
    "completed": ProjectStatus.COMPLETED,
    "processing": ProjectStatus.PROCESSING,
    "failed": ProjectStatus.FAILED,
}


class ProjectMetadata(BaseModel):
    project_id: str
    title: str
    status: ProjectStatus = ProjectStatus.CREATED
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    image_filename: str
    audio_filename: str
    image_path: str
    audio_path: str
    video_path: Optional[str] = None
    output_video_path: Optional[str] = None
    image_width: int
    image_height: int
    audio_duration: float
    transcript: Optional[TranscriptResult] = None
    annotation_plan: Optional[AnnotationPlan] = None
    processing_info: dict = Field(default_factory=dict)
    error: Optional[str] = None
    error_message: Optional[str] = None
    failed_stage: Optional[str] = None

    @field_validator("status", mode="before")
    @classmethod
    def _normalize_status(cls, v: object) -> ProjectStatus:
        if isinstance(v, ProjectStatus):
            return v
        if isinstance(v, str):
            mapped = _LEGACY_STATUS_MAP.get(v.strip().lower())
            if mapped is not None:
                return mapped
        raise ValueError(f"Invalid project status: {v}")


class TranscribeRequest(BaseModel):
    project_id: str


class GenerateAnnotationsRequest(BaseModel):
    project_id: str
    use_llm: bool = True


class UpdateAnnotationsRequest(BaseModel):
    annotations: list[AnnotationItem]


class RenderVideoRequest(BaseModel):
    project_id: str
    width: int = 1280
    height: int = 720
    fps: int = 24
