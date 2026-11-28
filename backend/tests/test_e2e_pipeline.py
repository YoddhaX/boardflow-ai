from __future__ import annotations

import subprocess
from pathlib import Path

import av
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.main import app

SAMPLE_DIR = Path(__file__).resolve().parents[2] / "sample_data"


def _load_fonts() -> tuple[ImageFont.FreeTypeFont | ImageFont.ImageFont, ImageFont.FreeTypeFont | ImageFont.ImageFont]:
    try:
        return (
            ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 40),
            ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 34),
        )
    except Exception:
        return ImageFont.load_default(), ImageFont.load_default()


def ensure_samples() -> dict[str, tuple[Path, Path]]:
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    title_font, body_font = _load_fonts()

    # 1. Math (dark board)
    math_img = SAMPLE_DIR / "math_question.png"
    math_wav = SAMPLE_DIR / "math_narration.wav"
    img = Image.new("RGB", (1280, 720), (18, 24, 38))
    draw = ImageDraw.Draw(img)
    draw.rectangle([24, 24, 1256, 696], outline=(51, 65, 85), width=3)
    draw.text((60, 55), "Mathematics — Linear Equations", font=title_font, fill=(56, 189, 248))
    draw.text((60, 125), "Q1. Solve for x:   2x + 5 = 15", font=body_font, fill=(248, 250, 252))
    draw.line([(60, 195), (1220, 195)], fill=(71, 85, 105), width=2)
    img.save(math_img)

    # 2. Physics (light whiteboard — tests light/dark polarity detection)
    phys_img = SAMPLE_DIR / "physics_question.png"
    phys_wav = SAMPLE_DIR / "physics_narration.wav"
    pimg = Image.new("RGB", (1280, 720), (248, 250, 252))
    pdraw = ImageDraw.Draw(pimg)
    pdraw.rectangle([24, 24, 1256, 696], outline=(203, 213, 225), width=3)
    pdraw.text((60, 55), "Physics — Newton's Second Law", font=title_font, fill=(29, 78, 216))
    pdraw.text((60, 125), "Q2. A block of mass m = 4 kg accelerates at a = 3 m/s^2. Find Force F.", font=body_font, fill=(15, 23, 42))
    pdraw.line([(60, 195), (1220, 195)], fill=(148, 163, 184), width=2)
    pimg.save(phys_img)

    # 3. Diagram (dark board with right-triangle diagram on left, solution space on right)
    diag_img = SAMPLE_DIR / "diagram_question.png"
    diag_wav = SAMPLE_DIR / "diagram_narration.wav"
    dimg = Image.new("RGB", (1280, 720), (15, 23, 42))
    ddraw = ImageDraw.Draw(dimg)
    ddraw.rectangle([24, 24, 1256, 696], outline=(51, 65, 85), width=3)
    ddraw.text((60, 50), "Geometry — Area of Right Triangle", font=title_font, fill=(56, 189, 248))
    ddraw.text((60, 105), "Q3. Find the area of the given triangle (b = 6 cm, h = 4 cm).", font=body_font, fill=(248, 250, 252))
    # Draw triangle on left half
    ddraw.polygon([(110, 560), (470, 560), (110, 260)], outline=(248, 250, 252), width=4)
    ddraw.text((260, 575), "b = 6 cm", font=body_font, fill=(250, 204, 21))
    ddraw.text((130, 390), "h = 4 cm", font=body_font, fill=(74, 222, 128))
    dimg.save(diag_img)

    return {
        "math": (math_img, math_wav),
        "physics": (phys_img, phys_wav),
        "diagram": (diag_img, diag_wav),
    }


@pytest.mark.parametrize("subject", ["math", "physics", "diagram"])
def test_end_to_end_subject_pipelines(subject: str) -> None:
    samples = ensure_samples()
    img_path, wav_path = samples[subject]
    assert wav_path.exists(), f"Missing sample audio {wav_path}"

    client = TestClient(app)

    # 1. Health
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"

    # 2. Upload
    with img_path.open("rb") as f_img, wav_path.open("rb") as f_aud:
        r_up = client.post(
            "/api/upload",
            files={
                "image": (img_path.name, f_img, "image/png"),
                "audio": (wav_path.name, f_aud, "audio/wav"),
            },
            data={"title": f"E2E {subject.title()} Test"},
        )
    assert r_up.status_code == 200, r_up.text
    proj = r_up.json()
    pid = proj["project_id"]
    assert proj["audio_duration"] > 1.0

    # 3. Transcribe
    r_tr = client.post("/api/transcribe", json={"project_id": pid})
    assert r_tr.status_code == 200, r_tr.text
    proj_tr = r_tr.json()
    assert proj_tr["status"] == "PROCESSING"
    assert len(proj_tr["transcript"]["segments"]) >= 1

    # 4. Generate Annotations
    r_ann = client.post("/api/generate-annotations", json={"project_id": pid, "use_llm": False})
    assert r_ann.status_code == 200, r_ann.text
    proj_ann = r_ann.json()
    assert proj_ann["status"] == "PROCESSING"
    anns = proj_ann["annotation_plan"]["annotations"]
    assert len(anns) >= 2

    # 5. Update Annotations (Editor endpoint check)
    r_edit = client.put(f"/api/projects/{pid}/annotations", json={"annotations": anns})
    assert r_edit.status_code == 200, r_edit.text

    # 6. Render Video (1080p @ 24fps)
    r_ren = client.post("/api/render-video", json={"project_id": pid, "width": 1920, "height": 1080, "fps": 24})
    assert r_ren.status_code == 200, r_ren.text
    proj_ren = r_ren.json()
    assert proj_ren["status"] == "COMPLETED"
    assert proj_ren["processing_info"]["render_stats"]["file_size_bytes"] > 10_000

    # 7. Stream Video & Verify MP4 streams with PyAV
    r_vid = client.get(f"/api/video/{pid}")
    assert r_vid.status_code == 200
    assert r_vid.headers["content-type"].startswith("video/mp4")

    out_mp4 = Path(proj_ren["video_path"])
    assert out_mp4.exists()
    with av.open(str(out_mp4)) as container:
        v_streams = [s for s in container.streams if s.type == "video"]
        a_streams = [s for s in container.streams if s.type == "audio"]
        assert len(v_streams) == 1
        assert len(a_streams) == 1
        assert v_streams[0].width == 1920
        assert v_streams[0].height == 1080
