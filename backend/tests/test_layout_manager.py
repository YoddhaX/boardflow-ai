from __future__ import annotations

from pathlib import Path

import av
import cv2
from fastapi.testclient import TestClient

from app.main import app
from app.models.schemas import AnnotationItem, AnnotationType, Position
from app.services.annotation_engine import render_annotations_on_frame
from app.services.layout_manager import (
    BBox,
    SafeZone,
    analyze_layout,
    check_collision,
    find_available_position,
    measure_annotation_bbox,
)
from app.services.video_renderer import prepare_canvas_1080p

SAMPLE_DIR = Path(__file__).resolve().parents[2] / "sample_data"


def test_collision_detection_and_reflow() -> None:
    existing = [BBox(50, 50, 200, 50)]
    assert check_collision(BBox(100, 60, 120, 40), existing, min_spacing=10)
    assert not check_collision(BBox(50, 130, 120, 40), existing, min_spacing=10)

    zones = [SafeZone(name="solution", x=0.5, y=0.2, width=0.45, height=0.7)]
    ann = AnnotationItem(
        id="t1",
        start_time=0.0,
        end_time=1.5,
        type=AnnotationType.handwriting,
        content="Area = 1/2 × base × height",
        position=Position(x=0, y=0),
        font_size=32,
    )
    placed1, bb1 = find_available_position(ann, zones, [], 1280, 720)
    placed2, bb2 = find_available_position(
        ann.model_copy(update={"id": "t2", "content": "Area = 12 cm²"}),
        zones,
        [bb1],
        1280,
        720,
    )
    assert not check_collision(bb2, [bb1], min_spacing=10, canvas_w=1280, canvas_h=720)
    assert placed2.position.y >= placed1.position.y + bb1.height


def test_triangle_zero_overlaps_and_responsive_resolutions() -> None:
    img_path = SAMPLE_DIR / "diagram_question.png"
    wav_path = SAMPLE_DIR / "diagram_narration.wav"
    assert img_path.exists() and wav_path.exists()

    layout = analyze_layout(img_path)
    prot_bboxes = [pz.to_bbox(layout.canvas_width, layout.canvas_height) for pz in layout.protection_zones]
    assert len(prot_bboxes) >= 1  # Triangle diagram protection zone

    client = TestClient(app)
    with img_path.open("rb") as f_img, wav_path.open("rb") as f_aud:
        r_up = client.post(
            "/api/upload",
            files={"image": ("diagram_question.png", f_img, "image/png"), "audio": ("diagram_narration.wav", f_aud, "audio/wav")},
            data={"title": "Triangle Layout Verification"},
        )
    assert r_up.status_code == 200
    pid = r_up.json()["project_id"]

    assert client.post("/api/transcribe", json={"project_id": pid}).status_code == 200
    r_ann = client.post("/api/generate-annotations", json={"project_id": pid, "use_llm": False})
    assert r_ann.status_code == 200
    plan_data = r_ann.json()["annotation_plan"]

    # Verify zero overlaps between non-highlight annotations and protection zones or each other
    placed_bboxes: list[BBox] = []
    for raw_ann in plan_data["annotations"]:
        ann = AnnotationItem.model_validate(raw_ann)
        if ann.type == AnnotationType.highlight:
            continue
        bb = measure_annotation_bbox(ann)
        assert not check_collision(bb, prot_bboxes, min_spacing=4, canvas_w=layout.canvas_width, canvas_h=layout.canvas_height), (
            f"Annotation '{ann.content}' collided with protection zone or canvas edge: {bb}"
        )
        assert not check_collision(bb, placed_bboxes, min_spacing=4), (
            f"Annotation '{ann.content}' collided with another annotation: {bb}"
        )
        placed_bboxes.append(bb)

    # Render 1080p MP4
    r_ren = client.post("/api/render-video", json={"project_id": pid, "width": 1920, "height": 1080, "fps": 24})
    assert r_ren.status_code == 200
    out_mp4 = Path(r_ren.json()["video_path"])
    assert out_mp4.exists()

    # Extract final frame from rendered MP4 for visual verification
    with av.open(str(out_mp4)) as container:
        last_frame = None
        for frame in container.decode(video=0):
            last_frame = frame.to_ndarray(format="bgr24")
        assert last_frame is not None
        cv2.imwrite(str(SAMPLE_DIR / "triangle_fixed_frame.png"), last_frame)

    # Also verify responsive rendering at 1280x720 and 1080x1920
    from app.models.schemas import AnnotationPlan

    plan_obj = AnnotationPlan.model_validate(plan_data)
    for tw, th in [(1280, 720), (1920, 1080), (1080, 1920)]:
        canvas, sx, sy, _, _ = prepare_canvas_1080p(img_path, tw, th)
        frame = render_annotations_on_frame(canvas, plan_obj, plan_obj.duration, scale_x=sx, scale_y=sy, debug_boxes=(tw == 1920))
        assert frame.shape == (th, tw, 3)
        if tw == 1920:
            cv2.imwrite(str(SAMPLE_DIR / "triangle_debug_frame.png"), cv2.cvtColor(frame, cv2.COLOR_RGB2BGR))
