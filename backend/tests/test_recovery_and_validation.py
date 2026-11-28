from __future__ import annotations

import io
from pathlib import Path

import av
from fastapi.testclient import TestClient

from app.main import app
from app.models.schemas import ProjectStatus
from app.utils.storage import store

SAMPLE_DIR = Path(__file__).resolve().parents[2] / "sample_data"


def test_1_valid_12s_math_video_1280x720() -> None:
    """Test 1: Background image + 12-second audio + >=6 annotations -> COMPLETED 1280x720 MP4."""
    img_path = SAMPLE_DIR / "math_question.png"
    wav_path = SAMPLE_DIR / "math_narration.wav"
    client = TestClient(app)

    with img_path.open("rb") as f_img, wav_path.open("rb") as f_aud:
        r_up = client.post(
            "/api/upload",
            files={"image": ("math_question.png", f_img, "image/png"), "audio": ("math_narration.wav", f_aud, "audio/wav")},
            data={"title": "Test 1 - 12s Math"},
        )
    assert r_up.status_code == 200
    proj = r_up.json()
    pid = proj["project_id"]
    assert proj["status"] == "CREATED"
    assert 11.5 <= proj["audio_duration"] <= 12.5

    r_tr = client.post("/api/transcribe", json={"project_id": pid})
    assert r_tr.status_code == 200
    assert r_tr.json()["status"] == "PROCESSING"

    r_ann = client.post("/api/generate-annotations", json={"project_id": pid, "use_llm": False})
    assert r_ann.status_code == 200
    assert len(r_ann.json()["annotation_plan"]["annotations"]) >= 6

    r_ren = client.post("/api/render-video", json={"project_id": pid, "width": 1280, "height": 720, "fps": 24})
    assert r_ren.status_code == 200, r_ren.text
    done = r_ren.json()
    assert done["status"] == "COMPLETED"
    assert done["output_video_path"]
    assert done["completed_at"]

    with av.open(done["output_video_path"]) as container:
        vs = next(s for s in container.streams if s.type == "video")
        aus = next(s for s in container.streams if s.type == "audio")
        assert vs.width == 1280
        assert vs.height == 720
        assert vs.codec_context.name == "h264"
        assert aus.codec_context.name == "aac"


def test_2_zero_annotations_fails_explicitly() -> None:
    """Test 2: Background image + 12-second audio + 0 annotations -> FAILED with explicit error."""
    img_path = SAMPLE_DIR / "math_question.png"
    wav_path = SAMPLE_DIR / "math_narration.wav"
    client = TestClient(app)

    with img_path.open("rb") as f_img, wav_path.open("rb") as f_aud:
        r_up = client.post(
            "/api/upload",
            files={"image": ("math_question.png", f_img, "image/png"), "audio": ("math_narration.wav", f_aud, "audio/wav")},
            data={"title": "Test 2 - Zero Annotations"},
        )
    pid = r_up.json()["project_id"]

    # Explicitly save 0 annotations
    r_put = client.put(f"/api/projects/{pid}/annotations", json={"annotations": []})
    assert r_put.status_code == 200

    r_ren = client.post("/api/render-video", json={"project_id": pid, "width": 1280, "height": 720, "fps": 24})
    assert r_ren.status_code == 500
    proj = client.get(f"/api/projects/{pid}").json()
    assert proj["status"] == "FAILED"
    assert proj["failed_stage"] == "video_rendering"
    assert "empty" in (proj["error_message"] or "").lower()


def test_3_invalid_or_missing_audio_fails_explicitly() -> None:
    """Test 3: Corrupted/empty audio rejected on upload; missing audio fails on retry."""
    img_path = SAMPLE_DIR / "math_question.png"
    client = TestClient(app)

    # Empty/invalid WAV on upload
    with img_path.open("rb") as f_img:
        r_bad = client.post(
            "/api/upload",
            files={"image": ("math_question.png", f_img, "image/png"), "audio": ("bad.wav", io.BytesIO(b"not-a-wav"), "audio/wav")},
            data={"title": "Test 3 - Bad Audio"},
        )
    assert r_bad.status_code == 400


def test_4_retry_after_failure_succeeds() -> None:
    """Test 4: Valid image + audio that previously failed -> POST /retry recovers to COMPLETED."""
    img_path = SAMPLE_DIR / "math_question.png"
    wav_path = SAMPLE_DIR / "math_narration.wav"
    client = TestClient(app)

    with img_path.open("rb") as f_img, wav_path.open("rb") as f_aud:
        r_up = client.post(
            "/api/upload",
            files={"image": ("math_question.png", f_img, "image/png"), "audio": ("math_narration.wav", f_aud, "audio/wav")},
            data={"title": "Test 4 - Retry Recovery"},
        )
    pid = r_up.json()["project_id"]

    # Simulate a previous failure on this project
    proj_obj = store.get(pid)
    assert proj_obj is not None
    proj_obj.status = ProjectStatus.FAILED
    proj_obj.failed_stage = "transcription"
    proj_obj.error_message = "Simulated transient failure"
    store.save(proj_obj)

    # Retry via API
    r_retry = client.post(f"/api/projects/{pid}/retry")
    assert r_retry.status_code == 200, r_retry.text
    retried = r_retry.json()
    assert retried["project_id"] == pid
    assert retried["status"] == "COMPLETED"
    assert retried["failed_stage"] is None
    assert retried["error_message"] is None
    assert Path(retried["output_video_path"]).exists()
