from __future__ import annotations

import logging
import math
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Callable, Optional, Tuple

import av
import cv2
import imageio_ffmpeg
import numpy as np

from app.models.schemas import AnnotationPlan, Position
from app.services.annotation_engine import render_annotations_on_frame
from app.utils.render_registry import RenderCancelledError

logger = logging.getLogger(__name__)


def prepare_canvas_1080p(
    image_path: str | Path,
    target_w: int = 1920,
    target_h: int = 1080,
    top_align: bool = False,
    max_img_height_ratio: float = 1.0,
) -> Tuple[np.ndarray, float, float, int, int]:
    """Load background image, fit into target_w x target_h preserving aspect ratio.

    Returns (canvas_rgb, scale_x, scale_y, offset_x, offset_y).
    """
    bgr = cv2.imread(str(image_path))
    if bgr is None:
        raise ValueError(f"Could not read image: {image_path}")
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    ih, iw = rgb.shape[:2]

    # Sample border median color for seamless letterboxing
    border_pixels = np.vstack([rgb[0, :], rgb[-1, :], rgb[:, 0], rgb[:, -1]])
    pad_color = np.median(border_pixels, axis=0).astype(np.uint8)

    avail_h = int(round(target_h * max_img_height_ratio))
    scale = min(target_w / float(iw), avail_h / float(ih))
    new_w = max(2, int(round(iw * scale)))
    new_h = max(2, int(round(ih * scale)))
    resized = cv2.resize(rgb, (new_w, new_h), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)

    canvas = np.full((target_h, target_w, 3), pad_color, dtype=np.uint8)
    off_x = (target_w - new_w) // 2
    off_y = 0 if top_align else (target_h - new_h) // 2
    canvas[off_y : off_y + new_h, off_x : off_x + new_w] = resized

    return canvas, scale, scale, off_x, off_y


def render_video_mp4(
    image_path: str | Path,
    audio_path: str | Path,
    output_path: str | Path,
    plan: AnnotationPlan,
    target_w: int = 1920,
    target_h: int = 1080,
    fps: int = 24,
    debug_boxes: bool = False,
    cancel_event: Optional[threading.Event] = None,
    on_proc_start: Optional[Callable[[subprocess.Popen], None]] = None,
) -> dict:
    """Render synchronized animated annotations + original narration into an H.264 MP4."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    bgr_probe = cv2.imread(str(image_path))
    if bgr_probe is None:
        raise ValueError(f"Could not read image: {image_path}")
    src_h, src_w = bgr_probe.shape[:2]
    is_expanded = (plan.image_width != src_w) or (plan.image_height != src_h)

    if is_expanded:
        canvas, _, _, _, _ = prepare_canvas_1080p(
            image_path,
            target_w,
            target_h,
            top_align=True,
            max_img_height_ratio=0.44,
        )
        sx = target_w / float(plan.image_width)
        sy = target_h / float(plan.image_height)
        render_plan = plan
    else:
        canvas, sx, sy, off_x, off_y = prepare_canvas_1080p(image_path, target_w, target_h)
        # Shift plan coordinates by letterbox offset so they align with the placed image
        if off_x != 0 or off_y != 0:
            shifted_anns = []
            for ann in plan.annotations:
                update = {
                    "position": Position(
                        x=ann.position.x + int(off_x / sx),
                        y=ann.position.y + int(off_y / sy),
                    )
                }
                if ann.end_position is not None:
                    update["end_position"] = Position(
                        x=ann.end_position.x + int(off_x / sx),
                        y=ann.end_position.y + int(off_y / sy),
                    )
                shifted_anns.append(ann.model_copy(update=update))
            render_plan = plan.model_copy(update={"annotations": shifted_anns})
        else:
            render_plan = plan

    duration = max(1.0, float(plan.duration))
    total_frames = max(1, int(math.ceil(duration * fps)))

    ffmpeg_exe = shutil.which("ffmpeg") or imageio_ffmpeg.get_ffmpeg_exe()
    if not ffmpeg_exe or not Path(ffmpeg_exe).exists():
        raise RuntimeError("FFmpeg executable not found on system or in imageio-ffmpeg.")

    cmd = [
        ffmpeg_exe,
        "-y",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-s",
        f"{target_w}x{target_h}",
        "-pix_fmt",
        "rgb24",
        "-r",
        str(fps),
        "-i",
        "-",
        "-i",
        str(audio_path),
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-af",
        "aresample=async=1:first_pts=0",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        "-movflags",
        "+faststart",
        str(out),
    ]

    logger.info("Starting FFmpeg render: %s (%dx%d @ %dfps, %d frames)", out, target_w, target_h, fps, total_frames)
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if on_proc_start is not None:
        on_proc_start(proc)

    try:
        assert proc.stdin is not None
        for idx in range(total_frames):
            if cancel_event is not None and cancel_event.is_set():
                raise RenderCancelledError("Video rendering cancelled by user.")
            t = idx / float(fps)
            frame = render_annotations_on_frame(
                canvas,
                render_plan,
                t,
                scale_x=sx,
                scale_y=sy,
                debug_boxes=debug_boxes,
            )
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        stderr_bytes = proc.stderr.read() if proc.stderr else b""
        ret = proc.wait()
        logger.info("FFmpeg exited with returncode=%d for %s", ret, out)
        if cancel_event is not None and cancel_event.is_set():
            raise RenderCancelledError("Video rendering cancelled by user.")
        if ret != 0:
            err_msg = stderr_bytes.decode("utf-8", errors="replace")[-800:]
            raise RuntimeError(f"FFmpeg failed (returncode={ret}): {err_msg}")
    except RenderCancelledError:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        out.unlink(missing_ok=True)
        raise
    finally:
        if proc.poll() is None:
            proc.kill()

    validation = validate_rendered_video(
        out,
        expected_w=target_w,
        expected_h=target_h,
        expected_duration=duration,
    )

    return {
        "output_path": str(out),
        "width": target_w,
        "height": target_h,
        "fps": fps,
        "total_frames": total_frames,
        "duration": validation["duration"],
        "file_size_bytes": validation["file_size_bytes"],
        "ffmpeg_returncode": ret,
        "validated": True,
    }


def validate_rendered_video(
    video_path: str | Path,
    expected_w: int,
    expected_h: int,
    expected_duration: float,
) -> dict:
    """Verify rendered MP4 exists, has non-zero size, valid streams, resolution, and frames."""
    path = Path(video_path)
    if not path.exists():
        raise RuntimeError(f"Video validation failed: file does not exist at {path}")
    size_bytes = path.stat().st_size
    if size_bytes <= 0:
        raise RuntimeError(f"Video validation failed: file is empty (0 bytes) at {path}")

    with av.open(str(path)) as container:
        v_streams = [s for s in container.streams if s.type == "video"]
        a_streams = [s for s in container.streams if s.type == "audio"]
        if not v_streams:
            raise RuntimeError("Video validation failed: missing video stream.")
        if not a_streams:
            raise RuntimeError("Video validation failed: missing audio stream.")

        vs = v_streams[0]
        if vs.width != expected_w or vs.height != expected_h:
            raise RuntimeError(
                f"Video validation failed: expected {expected_w}x{expected_h}, got {vs.width}x{vs.height}"
            )

        dur = float(container.duration) / av.time_base if container.duration else 0.0
        tol = max(1.5, expected_duration * 0.15)
        if dur <= 0.1 or abs(dur - expected_duration) > tol:
            raise RuntimeError(
                f"Video validation failed: duration {dur:.2f}s does not match narration {expected_duration:.2f}s"
            )

        # Verify at least one frame decodes cleanly
        decoded_any = False
        for _frame in container.decode(video=0):
            decoded_any = True
            break
        if not decoded_any:
            raise RuntimeError("Video validation failed: no decodable video frames.")

    return {"file_size_bytes": size_bytes, "duration": round(dur, 3)}
