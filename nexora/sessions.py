"""In-memory session registry for workflow runs (UI-thread owned)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

ACTIVE_STATES = {"queued", "running", "paused"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Session:
    id: int
    workflow_name: str
    url: str
    state: str = "queued"
    progress: str = "Queued"
    error: str = ""
    screenshot: str = ""
    started_at: str = ""
    finished_at: str = ""
    paused: bool = False
    worker: Any = None
    result: Any = None

    @property
    def active(self) -> bool:
        return self.state in ACTIVE_STATES


class SessionManager:
    def __init__(self) -> None:
        self._items: dict[int, Session] = {}
        self._sequence = 0

    def create(self, workflow_name: str, url: str) -> Session:
        self._sequence += 1
        session = Session(id=self._sequence, workflow_name=workflow_name, url=url)
        self._items[session.id] = session
        return session

    def attach_worker(self, session_id: int, worker: Any) -> None:
        session = self._items.get(session_id)
        if session is not None:
            session.worker = worker

    def update(self, session_id: int, **fields) -> None:
        session = self._items.get(session_id)
        if session is None:
            return
        for key, value in fields.items():
            if hasattr(session, key):
                setattr(session, key, value)

    def finish(self, session_id: int, state: str, error: str = "",
               screenshot: str = "") -> None:
        session = self._items.get(session_id)
        if session is None:
            return
        session.state = state
        session.error = error
        session.screenshot = screenshot
        session.finished_at = _now()
        session.paused = False

    def stop(self, session_id: int) -> bool:
        session = self._items.get(session_id)
        if session is None or not session.active:
            return False
        session.paused = False
        if session.worker is not None:
            session.worker.request_stop()
        session.progress = "Stopping…"
        return True

    def pause(self, session_id: int, paused: bool) -> None:
        session = self._items.get(session_id)
        if session is None or not session.active:
            return
        session.paused = paused
        session.state = "paused" if paused else "running"
        session.progress = "Paused" if paused else "Running"

    def stop_all(self) -> int:
        stopped = 0
        for session in self._items.values():
            if session.active:
                session.paused = False
                if session.worker is not None:
                    session.worker.request_stop()
                session.progress = "Stopping…"
                stopped += 1
        return stopped

    def all(self) -> list[Session]:
        return sorted(self._items.values(), key=lambda s: s.id, reverse=True)

    def active(self) -> list[Session]:
        return [s for s in self._items.values() if s.active]

    def get(self, session_id: int) -> Session | None:
        return self._items.get(session_id)

    def clear_finished(self) -> None:
        self._items = {k: v for k, v in self._items.items() if v.active}
