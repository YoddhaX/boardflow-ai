from __future__ import annotations

import pytest

from app.config import settings
from app.utils.storage import store


@pytest.fixture(autouse=True)
def isolated_test_storage(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure pytest runs use isolated temporary storage and never pollute production data."""
    root = tmp_path_factory.mktemp("aas_test_env")
    uploads = root / "uploads"
    outputs = root / "outputs"
    data = root / "data"
    uploads.mkdir(parents=True, exist_ok=True)
    outputs.mkdir(parents=True, exist_ok=True)
    data.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(settings, "upload_dir", str(uploads))
    monkeypatch.setattr(settings, "output_dir", str(outputs))
    monkeypatch.setattr(settings, "data_dir", str(data))
    monkeypatch.setattr(store, "data_dir", data)
