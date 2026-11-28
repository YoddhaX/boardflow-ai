from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from typing import Optional

import av
import imageio_ffmpeg
import numpy as np
from faster_whisper import WhisperModel

from app.config import settings
from app.models.schemas import TranscriptResult, TranscriptSegment, TranscriptWord

logger = logging.getLogger(__name__)

_whisper_model: Optional[WhisperModel] = None


def get_whisper_model() -> WhisperModel:
    global _whisper_model
    if _whisper_model is None:
        logger.info(
            "Loading faster-whisper model=%s device=%s compute_type=%s",
            settings.whisper_model,
            settings.whisper_device,
            settings.whisper_compute_type,
        )
        _whisper_model = WhisperModel(
            settings.whisper_model,
            device=settings.whisper_device,
            compute_type=settings.whisper_compute_type,
        )
    return _whisper_model


def get_audio_duration(audio_path: str | Path) -> float:
    """Return validated audio duration in seconds using PyAV with FFmpeg fallback."""
    path = Path(audio_path)
    if not path.exists() or path.stat().st_size == 0:
        raise ValueError(f"Audio file is missing or empty: {path}")

    duration = 0.0
    try:
        with av.open(str(path)) as container:
            audio_stream = next((s for s in container.streams if s.type == "audio"), None)
            if audio_stream is None:
                raise ValueError("No audio stream found in uploaded file.")
            if container.duration is not None and container.duration > 0:
                duration = float(container.duration) / av.time_base
            elif audio_stream.duration and audio_stream.time_base:
                duration = float(audio_stream.duration * audio_stream.time_base)
            else:
                total = 0.0
                for frame in container.decode(audio=0):
                    if frame.samples and frame.sample_rate:
                        total += frame.samples / float(frame.sample_rate)
                duration = total
    except Exception as exc:
        logger.warning("PyAV duration probe failed for %s (%s); trying FFmpeg decode", path, exc)
        samples = _decode_audio_16k_mono(path)
        duration = len(samples) / 16000.0

    duration = round(float(duration), 3)
    if duration <= 0.05:
        raise ValueError(f"Audio file has zero or invalid duration ({duration}s): {path.name}")
    return duration


def _decode_audio_16k_mono(audio_path: Path) -> np.ndarray:
    """Decode any audio file (MP3, WAV, M4A) to 16kHz mono float32 numpy array via FFmpeg."""
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        ffmpeg_exe,
        "-nostdin",
        "-threads",
        "0",
        "-i",
        str(audio_path),
        "-f",
        "f32le",
        "-ac",
        "1",
        "-acodec",
        "pcm_f32le",
        "-ar",
        "16000",
        "-",
    ]
    res = subprocess.run(cmd, capture_output=True, check=True)
    return np.frombuffer(res.stdout, dtype=np.float32).copy()


def transcribe_audio(audio_path: str | Path) -> TranscriptResult:
    """Transcribe narration audio with word-level timestamps."""
    path = Path(audio_path)
    if not path.exists():
        raise FileNotFoundError(f"Audio file not found: {path}")

    duration = get_audio_duration(path)
    model = get_whisper_model()
    audio_array = _decode_audio_16k_mono(path)

    segments_iter, info = model.transcribe(
        audio_array,
        word_timestamps=True,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 350},
    )

    segments: list[TranscriptSegment] = []
    full_text_parts: list[str] = []

    for idx, seg in enumerate(segments_iter):
        text = (seg.text or "").strip()
        if not text:
            continue
        full_text_parts.append(text)

        words: list[TranscriptWord] = []
        if getattr(seg, "words", None):
            for w in seg.words:
                w_text = (w.word or "").strip()
                if not w_text:
                    continue
                w_start = max(0.0, float(w.start))
                w_end = max(w_start + 0.05, float(w.end))
                words.append(
                    TranscriptWord(
                        word=w_text,
                        start=round(w_start, 3),
                        end=round(w_end, 3),
                        probability=round(float(getattr(w, "probability", 1.0)), 3),
                    )
                )
        else:
            # Deterministic fallback: distribute words evenly across segment
            raw_words = text.split()
            seg_dur = max(0.2, float(seg.end) - float(seg.start))
            step = seg_dur / max(1, len(raw_words))
            for wi, w_text in enumerate(raw_words):
                ws = float(seg.start) + wi * step
                we = ws + step * 0.9
                words.append(
                    TranscriptWord(
                        word=w_text,
                        start=round(ws, 3),
                        end=round(we, 3),
                        probability=1.0,
                    )
                )

        segments.append(
            TranscriptSegment(
                id=idx,
                start=round(max(0.0, float(seg.start)), 3),
                end=round(max(float(seg.start) + 0.1, float(seg.end)), 3),
                text=text,
                words=words,
            )
        )

    detected_duration = round(float(getattr(info, "duration", duration) or duration), 3)
    return TranscriptResult(
        language=getattr(info, "language", "en") or "en",
        duration=max(duration, detected_duration),
        full_text=" ".join(full_text_parts).strip(),
        segments=segments,
    )
