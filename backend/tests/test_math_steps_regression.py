from __future__ import annotations

import asyncio
from pathlib import Path

from app.models.schemas import TranscriptResult, TranscriptSegment
from app.services.ai_planner import generate_annotation_plan
from app.services.annotation_scheduler import schedule_annotations

SAMPLE_DIR = Path(__file__).resolve().parents[2] / "sample_data"


def _run_plan(segments: list[tuple[float, float, str]], duration: float) -> list[str]:
    transcript = TranscriptResult(
        language="en",
        duration=duration,
        full_text=" ".join(t for _, _, t in segments),
        segments=[
            TranscriptSegment(id=i, start=s, end=e, text=t, words=[])
            for i, (s, e, t) in enumerate(segments)
        ],
    )
    img_path = SAMPLE_DIR / "math_question.png"
    plan = schedule_annotations(
        asyncio.run(generate_annotation_plan(img_path, transcript, use_llm=False))
    )
    return [a.content for a in plan.annotations if a.type.value in {"handwriting", "text"}]


def test_distance_formula_preserves_all_six_intermediate_steps() -> None:
    contents = _run_plan(
        [
            (0.5, 7.3, "Hello students. So, the question reads as find the distance between the points A 1, 2 and"),
            (7.3, 15.7, "4, 6 options are 3 units, 4 units, 5 units and 6 units."),
            (15.7, 24.5, "Distance between 2 points is given as under root of x 2 minus x 1 whole square plus y 2 minus y 1 whole square."),
            (30.6, 39.6, "We will get x 2 as 4 and we will write as 4 minus 1 whole square plus"),
            (39.6, 47.2, "y 2 is 6. So, we will write as 6 minus 2 whole square."),
            (47.2, 57.2, "So, d comes out to be under root of 3 square plus 4 square, which will be equal to under root of 9 plus 16."),
            (57.2, 66.0, "Which comes out to be under root 25. So, the answer will be d is equal to 5 units."),
            (66.0, 69.7, "Option number c will be the answer. Thank you."),
        ],
        duration=70.8,
    )
    joined = " | ".join(contents)
    assert "A = (1, 2)" in joined
    assert "B = (4, 6)" in joined
    assert "d = √((x2 - x1)² + (y2 - y1)²)" in joined
    assert "d = √((4 - 1)² + (6 - 2)²)" in joined
    assert "d = √(3² + 4²)" in joined
    assert "d = √(9 + 16)" in joined
    assert "d = √25" in joined
    assert "d = 5 units" in joined
    assert "Option (C)" in joined
    assert "..." not in joined and "…" not in joined


def test_sphere_volume_steps() -> None:
    contents = _run_plan(
        [
            (0.5, 4.0, "Given radius r equals 2 centimeters."),
            (4.0, 9.0, "Formula V = 4/3 * pi * r cubed."),
            (9.0, 14.0, "Therefore V = 33.51 cm³."),
        ],
        duration=15.0,
    )
    joined = " | ".join(contents)
    assert "r = 2 cm" in joined
    assert "V = 4/3 × π × r³" in joined or "V = 4/3" in joined
    assert "V = 33.51 cm³" in joined


def test_cube_surface_area_steps() -> None:
    contents = _run_plan(
        [
            (0.5, 4.0, "Given side a equals 5 centimeters."),
            (4.0, 8.5, "Formula SA = 6 * a squared."),
            (8.5, 13.0, "Therefore SA = 150 square centimeters."),
        ],
        duration=14.0,
    )
    joined = " | ".join(contents)
    assert "a = 5 cm" in joined
    assert "SA = 6 × a²" in joined
    assert "SA = 150 cm²" in joined


def test_cone_to_sphere_volume_steps() -> None:
    contents = _run_plan(
        [
            (0.5, 4.0, "Given r equals 3 centimeters, h equals 12 centimeters."),
            (4.0, 9.0, "Formula 1/3 * pi * r squared * h = 4/3 * pi * R cubed."),
            (9.0, 13.0, "Therefore R = 3 centimeters."),
        ],
        duration=14.0,
    )
    joined = " | ".join(contents)
    assert "r = 3 cm" in joined
    assert "h = 12 cm" in joined
    assert "R = 3 cm" in joined
