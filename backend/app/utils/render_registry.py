from __future__ import annotations

import subprocess
import threading
from dataclasses import dataclass, field
from typing import Optional


class RenderCancelledError(RuntimeError):
    """Raised when an active render job is cancelled by the user."""


@dataclass
class ActiveRenderJob:
    project_id: str
    cancel_event: threading.Event = field(default_factory=threading.Event)
    proc: Optional[subprocess.Popen] = None


_lock = threading.Lock()
_active_jobs: dict[str, ActiveRenderJob] = {}


def is_actively_rendering(project_id: str) -> bool:
    with _lock:
        return project_id in _active_jobs


def register_render(project_id: str) -> ActiveRenderJob:
    with _lock:
        if project_id in _active_jobs:
            raise RuntimeError(f"Project '{project_id}' is already actively rendering.")
        job = ActiveRenderJob(project_id=project_id)
        _active_jobs[project_id] = job
        return job


def attach_process(project_id: str, proc: subprocess.Popen) -> None:
    with _lock:
        job = _active_jobs.get(project_id)
        if job is not None:
            job.proc = proc


def cancel_render(project_id: str) -> bool:
    """Signal cancellation and terminate any active FFmpeg subprocess.

    Returns True if an active job was found and signalled.
    """
    with _lock:
        job = _active_jobs.get(project_id)
        if job is None:
            return False
        job.cancel_event.set()
        proc = job.proc
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
        except Exception:
            pass
    return True


def release_render(project_id: str) -> None:
    with _lock:
        _active_jobs.pop(project_id, None)
