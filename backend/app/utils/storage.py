from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from app.config import settings
from app.models.schemas import ProjectMetadata


class ProjectStore:
    """Simple, atomic JSON-backed project store."""

    def __init__(self, data_dir: Optional[Path] = None) -> None:
        self.data_dir = data_dir or settings.data_path
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def _project_file(self, project_id: str) -> Path:
        return self.data_dir / f"{project_id}.json"

    def save(self, project: ProjectMetadata) -> ProjectMetadata:
        project.updated_at = datetime.now(timezone.utc).isoformat()
        target = self._project_file(project.project_id)
        tmp = target.with_suffix(".tmp")
        tmp.write_text(project.model_dump_json(indent=2), encoding="utf-8")
        tmp.replace(target)
        return project

    def get(self, project_id: str) -> Optional[ProjectMetadata]:
        target = self._project_file(project_id)
        if not target.exists():
            return None
        return ProjectMetadata.model_validate_json(target.read_text(encoding="utf-8"))

    def list_all(self) -> list[ProjectMetadata]:
        projects: list[ProjectMetadata] = []
        for path in sorted(self.data_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                projects.append(ProjectMetadata.model_validate_json(path.read_text(encoding="utf-8")))
            except Exception:
                continue
        return projects

    def delete(self, project_id: str) -> bool:
        target = self._project_file(project_id)
        if target.exists():
            target.unlink()
            return True
        return False


store = ProjectStore()
