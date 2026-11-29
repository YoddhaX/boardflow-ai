from __future__ import annotations

import logging
import re
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import cv2
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.config import settings
from app.models.schemas import (
    AnnotationPlan,
    GenerateAnnotationsRequest,
    ProjectMetadata,
    ProjectStatus,
    RenderVideoRequest,
    TranscribeRequest,
    UpdateAnnotationsRequest,
)
from app.services.ai_planner import generate_annotation_plan
from app.services.synchronization import synchronize_plan, validate_synchronization
from app.services.transcription import get_audio_duration, transcribe_audio
from app.services.video_renderer import render_video_mp4
from app.utils.render_registry import (
    RenderCancelledError,
    attach_process,
    cancel_render,
    is_actively_rendering,
    register_render,
    release_render,
)
from app.utils.storage import store

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["annotation-system"])

ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg"}
ALLOWED_AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".mpeg"}
_PROJECT_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{4,64}$")


def _validate_project_id(project_id: str) -> str:
    if not _PROJECT_ID_RE.match(project_id):
        raise HTTPException(status_code=400, detail="Invalid project_id format.")
    return project_id


def _safe_unlink(path: Path, allowed_root: Path) -> bool:
    """Delete a file only if it resolves strictly inside `allowed_root`."""
    try:
        resolved = path.resolve()
        root = allowed_root.resolve()
        if not resolved.is_relative_to(root) or resolved == root:
            logger.warning("Blocked unsafe file deletion outside %s: %s", root, resolved)
            return False
        if resolved.exists() and resolved.is_file():
            resolved.unlink()
            return True
    except Exception as exc:
        logger.warning("Failed to delete file %s: %s", path, exc)
    return False


def _safe_rmtree(path: Path, allowed_root: Path) -> bool:
    """Delete a directory only if it resolves strictly inside `allowed_root`."""
    try:
        resolved = path.resolve()
        root = allowed_root.resolve()
        if not resolved.is_relative_to(root) or resolved == root:
            logger.warning("Blocked unsafe directory deletion outside %s: %s", root, resolved)
            return False
        if resolved.exists() and resolved.is_dir():
            shutil.rmtree(resolved)
            return True
    except Exception as exc:
        logger.warning("Failed to delete directory %s: %s", path, exc)
    return False


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _require_project(project_id: str) -> ProjectMetadata:
    _validate_project_id(project_id)
    project = store.get(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found")
    return project


def _mark_failed(
    project: ProjectMetadata,
    stage: str,
    exc: Exception,
) -> ProjectMetadata:
    err_type = type(exc).__name__
    err_msg = f"{err_type}: {exc}"
    logger.exception(
        "Project %s failed at stage=%s | image=%s | audio=%s | duration=%.2fs | annotations=%d | error=%s",
        project.project_id,
        stage,
        project.image_path,
        project.audio_path,
        project.audio_duration,
        len(project.annotation_plan.annotations) if project.annotation_plan else 0,
        err_msg,
    )
    project.status = ProjectStatus.FAILED
    project.failed_stage = stage
    project.error = err_msg
    project.error_message = err_msg
    return store.save(project)


def _validate_annotation_plan(plan: AnnotationPlan, audio_duration: float) -> None:
    if not plan.annotations:
        raise ValueError("Annotation plan is empty (0 annotations); cannot render video without annotations.")
    for idx, ann in enumerate(plan.annotations):
        if ann.end_time <= ann.start_time:
            raise ValueError(f"Annotation {ann.id} (#{idx}) has invalid timestamps: {ann.start_time} >= {ann.end_time}")
        if ann.start_time > audio_duration + 0.5:
            raise ValueError(f"Annotation {ann.id} start_time {ann.start_time}s exceeds audio duration {audio_duration}s")
        if ann.position.x < 0 or ann.position.y < 0 or ann.position.x >= plan.image_width or ann.position.y >= plan.image_height:
            raise ValueError(f"Annotation {ann.id} coordinates ({ann.position.x}, {ann.position.y}) out of bounds")
        if ann.type.value in {"handwriting", "text"}:
            txt = ann.content.strip()
            if not txt:
                raise ValueError(f"Annotation {ann.id} has empty text content.")
            if (txt.endswith("...") or txt.endswith("…")) and not re.search(r",\s*(?:\.\.\.|…)$", txt):
                raise ValueError(f"Annotation {ann.id} contains truncated placeholder ellipsis: '{txt}'")
            if txt.count("(") != txt.count(")"):
                raise ValueError(f"Annotation {ann.id} has unbalanced parentheses: '{txt}'")


def _validate_input_files(project: ProjectMetadata) -> None:
    img = Path(project.image_path)
    aud = Path(project.audio_path)
    if not img.exists() or img.stat().st_size == 0:
        raise FileNotFoundError(f"Background image missing or empty: {img}")
    if cv2.imread(str(img)) is None:
        raise ValueError(f"Background image cannot be decoded: {img}")
    if not aud.exists() or aud.stat().st_size == 0:
        raise FileNotFoundError(f"Narration audio missing or empty: {aud}")
    dur = get_audio_duration(aud)
    project.audio_duration = dur


@router.get("/health")
def health_check() -> dict:
    return {
        "status": "ok",
        "service": "automated-annotation-system",
        "whisper_model": settings.whisper_model,
        "llm_configured": bool(settings.openai_api_key),
    }


@router.post("/upload", response_model=ProjectMetadata)
async def upload_inputs(
    image: UploadFile = File(...),
    audio: UploadFile = File(...),
    title: Optional[str] = Form(None),
) -> ProjectMetadata:
    img_ext = Path(image.filename or "").suffix.lower()
    aud_ext = Path(audio.filename or "").suffix.lower()

    if img_ext not in ALLOWED_IMAGE_EXTS:
        raise HTTPException(status_code=400, detail=f"Unsupported image format '{img_ext}'. Allowed: PNG, JPG, JPEG.")
    if aud_ext not in ALLOWED_AUDIO_EXTS:
        raise HTTPException(status_code=400, detail=f"Unsupported audio format '{aud_ext}'. Allowed: MP3, WAV, M4A, MPEG.")

    project_id = uuid.uuid4().hex[:12]
    proj_upload_dir = settings.upload_path / project_id
    proj_upload_dir.mkdir(parents=True, exist_ok=True)

    image_path = proj_upload_dir / f"background{img_ext}"
    audio_path = proj_upload_dir / f"narration{aud_ext}"

    try:
        with image_path.open("wb") as f:
            shutil.copyfileobj(image.file, f)
        with audio_path.open("wb") as f:
            shutil.copyfileobj(audio.file, f)
    finally:
        await image.close()
        await audio.close()

    bgr = cv2.imread(str(image_path))
    if bgr is None:
        shutil.rmtree(proj_upload_dir, ignore_errors=True)
        raise HTTPException(status_code=400, detail="Uploaded image could not be decoded.")
    ih, iw = bgr.shape[:2]

    try:
        audio_duration = get_audio_duration(audio_path)
    except Exception as exc:
        shutil.rmtree(proj_upload_dir, ignore_errors=True)
        raise HTTPException(status_code=400, detail=f"Uploaded audio is invalid or empty: {exc}")

    logger.info(
        "Uploaded project=%s | image=%s (%dx%d) | audio=%s (%.2fs)",
        project_id,
        image_path,
        iw,
        ih,
        audio_path,
        audio_duration,
    )

    project = ProjectMetadata(
        project_id=project_id,
        title=(title or Path(image.filename or "Untitled Project").stem).strip(),
        status=ProjectStatus.CREATED,
        image_filename=image.filename or f"background{img_ext}",
        audio_filename=audio.filename or f"narration{aud_ext}",
        image_path=str(image_path),
        audio_path=str(audio_path),
        image_width=iw,
        image_height=ih,
        audio_duration=audio_duration,
    )
    return store.save(project)


@router.post("/transcribe", response_model=ProjectMetadata)
def transcribe_project(req: TranscribeRequest) -> ProjectMetadata:
    project = _require_project(req.project_id)
    project.status = ProjectStatus.PROCESSING
    project.started_at = project.started_at or _now_iso()
    project.failed_stage = None
    project.error = None
    project.error_message = None
    store.save(project)

    t0 = time.perf_counter()
    try:
        _validate_input_files(project)
        transcript = transcribe_audio(project.audio_path)
        if not transcript.segments:
            raise ValueError("Transcription produced 0 speech segments.")
        project.transcript = transcript
        project.processing_info["transcription_sec"] = round(time.perf_counter() - t0, 2)
        logger.info("Transcribed project=%s | segments=%d", project.project_id, len(transcript.segments))
        return store.save(project)
    except Exception as exc:
        _mark_failed(project, "transcription", exc)
        raise HTTPException(status_code=500, detail=f"Transcription failed: {exc}")


@router.post("/generate-annotations", response_model=ProjectMetadata)
async def generate_annotations(req: GenerateAnnotationsRequest) -> ProjectMetadata:
    project = _require_project(req.project_id)
    if project.transcript is None:
        raise HTTPException(status_code=400, detail="Project must be transcribed before generating annotations.")

    project.status = ProjectStatus.PROCESSING
    project.started_at = project.started_at or _now_iso()
    store.save(project)

    t0 = time.perf_counter()
    try:
        raw_plan = await generate_annotation_plan(
            project.image_path,
            project.transcript,
            use_llm=req.use_llm,
        )
        synced_plan = synchronize_plan(raw_plan)
        _validate_annotation_plan(synced_plan, project.audio_duration)
        sync_report = validate_synchronization(
            synced_plan, project.transcript, project.audio_duration, settings.video_fps
        )
        project.annotation_plan = synced_plan
        project.failed_stage = None
        project.error = None
        project.error_message = None
        project.processing_info["planning_sec"] = round(time.perf_counter() - t0, 2)
        project.processing_info["sync_report"] = sync_report
        logger.info(
            "Planned annotations for project=%s | count=%d",
            project.project_id,
            len(synced_plan.annotations),
        )
        return store.save(project)
    except Exception as exc:
        _mark_failed(project, "annotation_planning", exc)
        raise HTTPException(status_code=500, detail=f"Annotation planning failed: {exc}")


@router.put("/projects/{project_id}/annotations", response_model=ProjectMetadata)
def update_annotations(project_id: str, req: UpdateAnnotationsRequest) -> ProjectMetadata:
    project = _require_project(project_id)
    plan = AnnotationPlan(
        annotations=req.annotations,
        image_width=project.image_width,
        image_height=project.image_height,
        duration=max(1.0, project.audio_duration),
    )
    synced = synchronize_plan(plan)
    project.annotation_plan = synced
    return store.save(project)


def _reconcile_stale_status(project: ProjectMetadata) -> ProjectMetadata:
    """Clear stale processing locks if no render job is genuinely active in memory."""
    if project.status != ProjectStatus.PROCESSING:
        return project
    if is_actively_rendering(project.project_id):
        return project

    changed = False
    if project.processing_info.get("active_render"):
        project.processing_info.pop("active_render", None)
        vpath = project.output_video_path or project.video_path
        if vpath and Path(vpath).exists() and Path(vpath).stat().st_size > 0:
            project.status = ProjectStatus.COMPLETED
            project.completed_at = project.completed_at or _now_iso()
        else:
            project.status = ProjectStatus.FAILED
            project.failed_stage = "video_rendering"
            msg = "Render interrupted or stale processing lock cleared."
            project.error = msg
            project.error_message = msg
        changed = True
    else:
        # Project finished transcription/planning or had a legacy status; check if MP4 already exists
        vpath = project.output_video_path or project.video_path
        if vpath and Path(vpath).exists() and Path(vpath).stat().st_size > 0:
            project.status = ProjectStatus.COMPLETED
            project.completed_at = project.completed_at or _now_iso()
            changed = True

    if changed:
        store.save(project)
    return project


def _execute_render(project: ProjectMetadata, width: int, height: int, fps: int) -> ProjectMetadata:
    if project.annotation_plan is None:
        raise ValueError("Annotation plan is missing; generate annotations before rendering.")
    _validate_input_files(project)
    _validate_annotation_plan(project.annotation_plan, project.audio_duration)

    job = register_render(project.project_id)
    out_path = settings.output_path / f"{project.project_id}.mp4"
    t0 = time.perf_counter()
    try:
        render_stats = render_video_mp4(
            image_path=project.image_path,
            audio_path=project.audio_path,
            output_path=out_path,
            plan=project.annotation_plan,
            target_w=width,
            target_h=height,
            fps=fps,
            cancel_event=job.cancel_event,
            on_proc_start=lambda proc: attach_process(project.project_id, proc),
        )
        project.video_path = str(out_path)
        project.output_video_path = str(out_path)
        project.status = ProjectStatus.COMPLETED
        project.completed_at = _now_iso()
        project.failed_stage = None
        project.error = None
        project.error_message = None
        project.processing_info["render_sec"] = round(time.perf_counter() - t0, 2)
        project.processing_info["render_stats"] = render_stats
        logger.info(
            "Completed render for project=%s | output=%s | size=%d bytes",
            project.project_id,
            out_path,
            render_stats["file_size_bytes"],
        )
        return project
    finally:
        release_render(project.project_id)


@router.post("/render-video", response_model=ProjectMetadata)
def render_project_video(req: RenderVideoRequest) -> ProjectMetadata:
    project = _require_project(req.project_id)
    if is_actively_rendering(req.project_id):
        raise HTTPException(status_code=409, detail="Project is already actively rendering.")

    project.status = ProjectStatus.PROCESSING
    project.started_at = project.started_at or _now_iso()
    project.processing_info["active_render"] = True
    store.save(project)

    try:
        project = _execute_render(project, req.width, req.height, req.fps)
        return project
    except RenderCancelledError as exc:
        _mark_failed(project, "cancelled", exc)
        raise HTTPException(status_code=499, detail=str(exc))
    except Exception as exc:
        _mark_failed(project, "video_rendering", exc)
        raise HTTPException(status_code=500, detail=f"Video rendering failed: {exc}")
    finally:
        project.processing_info.pop("active_render", None)
        store.save(project)


@router.post("/projects/{project_id}/retry", response_model=ProjectMetadata)
async def retry_project(project_id: str) -> ProjectMetadata:
    project = _require_project(project_id)
    if is_actively_rendering(project_id):
        raise HTTPException(status_code=409, detail="Project is already actively rendering.")

    project.status = ProjectStatus.PROCESSING
    project.started_at = _now_iso()
    project.completed_at = None
    project.failed_stage = None
    project.error = None
    project.error_message = None
    project.processing_info["active_render"] = True
    store.save(project)

    stage = "input_validation"
    try:
        _validate_input_files(project)

        if project.transcript is None or not project.transcript.segments:
            stage = "transcription"
            t0 = time.perf_counter()
            project.transcript = transcribe_audio(project.audio_path)
            project.processing_info["transcription_sec"] = round(time.perf_counter() - t0, 2)
            store.save(project)

        if project.annotation_plan is None or not project.annotation_plan.annotations:
            stage = "annotation_planning"
            t1 = time.perf_counter()
            raw_plan = await generate_annotation_plan(project.image_path, project.transcript, use_llm=True)
            project.annotation_plan = synchronize_plan(raw_plan)
            project.processing_info["planning_sec"] = round(time.perf_counter() - t1, 2)
            store.save(project)

        stage = "video_rendering"
        project = _execute_render(project, 1280, 720, 24)
        return project
    except RenderCancelledError as exc:
        _mark_failed(project, "cancelled", exc)
        raise HTTPException(status_code=499, detail=str(exc))
    except Exception as exc:
        _mark_failed(project, stage, exc)
        raise HTTPException(status_code=500, detail=f"Retry failed at {stage}: {exc}")
    finally:
        project.processing_info.pop("active_render", None)
        store.save(project)


@router.post("/projects/{project_id}/cancel", response_model=ProjectMetadata)
def cancel_project_render(project_id: str) -> ProjectMetadata:
    project = _require_project(project_id)
    cancelled = cancel_render(project_id)
    project.processing_info.pop("active_render", None)
    if cancelled or project.status == ProjectStatus.PROCESSING:
        project.status = ProjectStatus.FAILED
        project.failed_stage = "cancelled"
        msg = "Render cancelled by user."
        project.error = msg
        project.error_message = msg
        store.save(project)
    return project


@router.get("/projects", response_model=list[ProjectMetadata])
def list_projects() -> list[ProjectMetadata]:
    return [_reconcile_stale_status(p) for p in store.list_all()]


@router.get("/projects/{project_id}", response_model=ProjectMetadata)
def get_project(project_id: str) -> ProjectMetadata:
    return _reconcile_stale_status(_require_project(project_id))


def _delete_single_project(project_id: str) -> list[str]:
    project = _reconcile_stale_status(_require_project(project_id))

    if is_actively_rendering(project_id):
        raise HTTPException(
            status_code=409,
            detail="Cannot delete project while it is actively rendering. Cancel the render first.",
        )

    deleted_paths: list[str] = []

    proj_upload_dir = settings.upload_path / project_id
    if _safe_rmtree(proj_upload_dir, settings.upload_path):
        deleted_paths.append(str(proj_upload_dir))
    for p_str in (project.image_path, project.audio_path):
        if p_str and _safe_unlink(Path(p_str), settings.upload_path):
            deleted_paths.append(p_str)

    for v_str in (project.output_video_path, project.video_path, str(settings.output_path / f"{project_id}.mp4")):
        if v_str and _safe_unlink(Path(v_str), settings.output_path):
            deleted_paths.append(v_str)
    for tmp_file in settings.output_path.glob(f"{project_id}*"):
        if _safe_unlink(tmp_file, settings.output_path):
            deleted_paths.append(str(tmp_file))

    store.delete(project_id)
    logger.info("Deleted project=%s | removed_paths=%d", project_id, len(deleted_paths))
    return deleted_paths


@router.delete("/projects/{project_id}")
def delete_project(project_id: str) -> dict:
    deleted_paths = _delete_single_project(project_id)
    return {
        "status": "deleted",
        "project_id": project_id,
        "deleted_files": deleted_paths,
    }


@router.get("/projects/{project_id}/image")
def get_project_image(project_id: str) -> FileResponse:
    project = _require_project(project_id)
    path = Path(project.image_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Background image not found")
    return FileResponse(path, headers={"Cache-Control": "public, max-age=3600"})


@router.get("/projects/{project_id}/audio")
def get_project_audio(project_id: str) -> FileResponse:
    project = _require_project(project_id)
    path = Path(project.audio_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Audio narration not found")
    return FileResponse(path, headers={"Cache-Control": "public, max-age=3600"})


@router.get("/video/{project_id}")
def get_project_video(project_id: str, download: bool = False) -> FileResponse:
    project = _require_project(project_id)
    vpath = project.output_video_path or project.video_path
    if not vpath or not Path(vpath).exists():
        raise HTTPException(status_code=404, detail="Rendered video not found")
    headers = {}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{project.project_id}_annotated.mp4"'
    return FileResponse(vpath, media_type="video/mp4", headers=headers)
