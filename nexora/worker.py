"""Bridge between asyncio coroutines and Qt's thread-safe signals."""

from __future__ import annotations

import asyncio
import threading
from typing import Callable, Any

from PySide6.QtCore import QThread, Signal

from .logging_utils import get_logger

log = get_logger("worker")


class AsyncWorker(QThread):
    """Runs one coroutine on a private event loop.

    `factory` receives the worker itself, so a coroutine can inspect
    `worker.stop_requested` and cooperate with cancellation.
    """

    done = Signal(object)
    failed = Signal(str)
    progress = Signal(object)

    def __init__(self, factory: Callable[["AsyncWorker"], Any], parent=None) -> None:
        super().__init__(parent)
        self._factory = factory
        self.stop_requested = threading.Event()
        self._closed = False

    def request_stop(self) -> None:
        self.stop_requested.set()

    def run(self) -> None:  # noqa: D102 - QThread API
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            result = loop.run_until_complete(self._factory(self))
            if not self._closed:
                self.done.emit(result)
        except Exception as exc:  # noqa: BLE001 - surfaced to the UI
            log.exception("background task failed")
            if not self._closed:
                self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            self._closed = True
            try:
                loop.run_until_complete(loop.shutdown_asyncgens())
            except Exception:
                pass
            loop.close()

    def safe_close(self) -> None:
        self._closed = True


class TaskManager:
    """Owns running workers, launches them, and stops everything on shutdown."""

    def __init__(self) -> None:
        self._workers: set[AsyncWorker] = set()

    @property
    def active(self) -> int:
        return len(self._workers)

    def submit(
        self,
        factory: Callable[[AsyncWorker], Any],
        *,
        on_done: Callable[[Any], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        on_progress: Callable[[Any], None] | None = None,
    ) -> AsyncWorker:
        worker = AsyncWorker(factory)
        self._workers.add(worker)

        def cleanup() -> None:
            self._workers.discard(worker)
            worker.deleteLater()

        if on_done is not None:
            worker.done.connect(on_done)
        if on_error is not None:
            worker.failed.connect(on_error)
        if on_progress is not None:
            worker.progress.connect(on_progress)
        worker.finished.connect(cleanup)
        worker.start()
        return worker

    def stop_all(self, timeout_ms: int = 4000) -> None:
        workers = list(self._workers)
        for worker in workers:
            worker.request_stop()
        for worker in workers:
            if not worker.wait(timeout_ms):
                log.warning("worker did not stop within timeout; terminating")
                worker.terminate()
                worker.wait(1000)
