from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.models.schemas import ProjectStatus
from app.utils.render_registry import register_render, release_render
from app.utils.storage import store

SAMPLE_DIR = Path(__file__).resolve().parents[2] / "sample_data"


def _upload_sample(client: TestClient, title: str) -> dict:
    img_path = SAMPLE_DIR / "math_question.png"
    wav_path = SAMPLE_DIR / "math_narration.wav"
    with img_path.open("rb") as f_img, wav_path.open("rb") as f_aud:
        r = client.post(
            "/api/upload",
            files={
                "image": ("math_question.png", f_img, "image/png"),
                "audio": ("math_narration.wav", f_aud, "audio/wav"),
            },
            data={"title": title},
        )
    assert r.status_code == 200, r.text
    return r.json()


def test_delete_created_failed_missing_and_isolation() -> None:
    client = TestClient(app)

    # Create Project A (CREATED with 0 audio duration simulated) and Project B (to verify isolation)
    proj_a = _upload_sample(client, "Delete Test A")
    proj_b = _upload_sample(client, "Keep Test B")
    pid_a = proj_a["project_id"]
    pid_b = proj_b["project_id"]

    # Simulate 0-second audio + missing files on A
    obj_a = store.get(pid_a)
    assert obj_a is not None
    obj_a.audio_duration = 0.0
    store.save(obj_a)
    Path(obj_a.audio_path).unlink(missing_ok=True)

    r_del_a = client.delete(f"/api/projects/{pid_a}")
    assert r_del_a.status_code == 200, r_del_a.text
    assert r_del_a.json()["status"] == "deleted"
    assert client.get(f"/api/projects/{pid_a}").status_code == 404
    assert not (settings.upload_path / pid_a).exists()

    # Verify Project B is completely untouched
    r_b = client.get(f"/api/projects/{pid_b}")
    assert r_b.status_code == 200
    assert Path(r_b.json()["image_path"]).exists()
    assert Path(r_b.json()["audio_path"]).exists()

    # Simulate FAILED status on Project B, then delete it
    obj_b = store.get(pid_b)
    assert obj_b is not None
    obj_b.status = ProjectStatus.FAILED
    obj_b.error_message = "Simulated failure"
    store.save(obj_b)

    r_del_b = client.delete(f"/api/projects/{pid_b}")
    assert r_del_b.status_code == 200
    assert client.get(f"/api/projects/{pid_b}").status_code == 404


def test_delete_completed_with_mp4_and_block_processing() -> None:
    client = TestClient(app)
    proj = _upload_sample(client, "Delete Completed MP4")
    pid = proj["project_id"]

    assert client.post("/api/transcribe", json={"project_id": pid}).status_code == 200
    assert client.post("/api/generate-annotations", json={"project_id": pid, "use_llm": False}).status_code == 200
    r_ren = client.post("/api/render-video", json={"project_id": pid, "width": 1280, "height": 720, "fps": 24})
    assert r_ren.status_code == 200
    mp4_path = Path(r_ren.json()["output_video_path"])
    assert mp4_path.exists()

    # 1. Stale PROCESSING state (active_render=True with no live render job) is reconciled & deletable
    # 2. Genuinely active render blocks deletion with 409 until cancelled
    obj = store.get(pid)
    assert obj is not None
    obj.status = ProjectStatus.PROCESSING
    obj.processing_info["active_render"] = True
    store.save(obj)

    register_render(pid)
    try:
        r_block = client.delete(f"/api/projects/{pid}")
        assert r_block.status_code == 409
        assert mp4_path.exists()

        # Cancel active render, then release lock and delete
        r_cancel = client.post(f"/api/projects/{pid}/cancel")
        assert r_cancel.status_code == 200
        assert r_cancel.json()["status"] == "FAILED"
        assert r_cancel.json()["failed_stage"] == "cancelled"
    finally:
        release_render(pid)

    r_del = client.delete(f"/api/projects/{pid}")
    assert r_del.status_code == 200
    assert not mp4_path.exists()
    assert not (settings.upload_path / pid).exists()
    assert client.get(f"/api/projects/{pid}").status_code == 404

    # Invalid project_id / path traversal rejected
    assert client.delete("/api/projects/..%2Fetc").status_code in (400, 404)
