from __future__ import annotations

import asyncio
from pathlib import Path

from app.models.schemas import TranscriptResult, TranscriptSegment, TranscriptWord
from app.services.ai_planner import generate_annotation_plan
from app.services.synchronization import synchronize_plan, validate_synchronization

SAMPLE_DIR = Path(__file__).resolve().parents[2] / "sample_data"


def _build_transcript(
    segments_spec: list[tuple[float, float, str, list[tuple[str, float, float]]]],
    total_duration: float,
) -> TranscriptResult:
    segs = []
    for i, (s, e, txt, words) in enumerate(segments_spec):
        segs.append(
            TranscriptSegment(
                id=i,
                start=s,
                end=e,
                text=txt,
                words=[TranscriptWord(word=w, start=ws, end=we) for w, ws, we in words],
            )
        )
    return TranscriptResult(
        language="en",
        duration=total_duration,
        full_text=" ".join(t for _, _, t, _ in segments_spec),
        segments=segs,
    )


def test_leading_and_trailing_silence_sync() -> None:
    """Annotations must wait for speech after leading silence and preserve trailing silence."""
    tr = _build_transcript(
        [
            (
                3.2,
                7.0,
                "Given x equals 5.",
                [("Given", 3.2, 3.6), ("x", 4.5, 4.9), ("equals", 5.0, 5.4), ("5.", 5.5, 6.2)],
            )
        ],
        total_duration=10.5,
    )
    plan = synchronize_plan(
        asyncio.run(generate_annotation_plan(SAMPLE_DIR / "math_question.png", tr, use_llm=False))
    )
    report = validate_synchronization(plan, tr, audio_duration=10.5, fps=24)
    assert report["valid"] is True, report["issues"]
    assert report["first_speech_start"] == 3.2
    assert report["video_duration"] >= 10.5

    x_ann = next(a for a in plan.annotations if "x = 5" in a.content)
    # Must appear when "x equals 5" is spoken (~4.5s), NOT during 0..3.2s silence
    assert x_ann.start_time >= 4.4


def test_fast_vs_slow_speech_no_cumulative_drift() -> None:
    """Fast segments followed by pauses must not drift subsequent annotations late."""
    tr = _build_transcript(
        [
            (
                0.5,
                2.0,
                "Given a equals 2, b equals 3.",
                [("Given", 0.5, 0.7), ("a", 0.8, 0.9), ("equals", 0.9, 1.1), ("2,", 1.1, 1.3), ("b", 1.4, 1.5), ("equals", 1.5, 1.7), ("3.", 1.7, 2.0)],
            ),
            # 3-second pause before next sentence
            (
                5.0,
                9.5,
                "Therefore c equals 5.",
                [("Therefore", 5.0, 5.6), ("c", 6.8, 7.2), ("equals", 7.3, 7.8), ("5.", 7.9, 8.5)],
            ),
        ],
        total_duration=10.0,
    )
    plan = synchronize_plan(
        asyncio.run(generate_annotation_plan(SAMPLE_DIR / "math_question.png", tr, use_llm=False))
    )
    report = validate_synchronization(plan, tr, audio_duration=10.0, fps=24)
    assert report["valid"] is True, report["issues"]

    c_ann = next(a for a in plan.annotations if "c = 5" in a.content)
    # Anchored right to "c equals 5" (6.8s..7.9s), neither premature (<5.0s) nor drifted (>8.5s)
    assert 6.5 <= c_ann.start_time <= 8.1
