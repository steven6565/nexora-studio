"""Workflow editor and session runner UI."""

from __future__ import annotations

import json

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QPushButton, QSpinBox, QSplitter, QVBoxLayout,
    QWidget,
)

from . import paths
from .context import AppContext
from .qa_engine import QaResult, QaRunner, host_of, normalize_url
from .ui_common import cell, colors, fmt_ms, fmt_time, make_table
from .ui_widgets import PageHeader, Section, show_toast
from .workflows import (
    STEP_KINDS, STEP_LABELS, Workflow, WorkflowStep, template_workflow,
    validate_workflow, workflow_from_json,
)


class WorkflowsPage(QWidget):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._rows: list = []
        self.current: Workflow | None = None
        self._sessions: dict[int, int] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        header = PageHeader(
            "Workflows & Sessions",
            "Assertion-based QA steps for approved, non-monetized test environments.")
        new_btn = QPushButton("New")
        new_btn.clicked.connect(self._new)
        self.save_btn = QPushButton("Save workflow")
        self.save_btn.setProperty("variant", "primary")
        self.save_btn.clicked.connect(self._save)
        del_btn = QPushButton("Delete")
        del_btn.setProperty("variant", "danger")
        del_btn.clicked.connect(self._delete)
        for button in (new_btn, del_btn, self.save_btn):
            header.add_action(button)
        layout.addWidget(header)

        splitter = QSplitter(Qt.Horizontal)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 8, 0)
        title = QLabel("Saved workflows")
        title.setObjectName("H2")
        left_layout.addWidget(title)
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._select_row)
        left_layout.addWidget(self.list, 1)
        splitter.addWidget(left)

        right = QWidget()
        editor = QVBoxLayout(right)
        editor.setContentsMargins(8, 0, 0, 0)

        row = QHBoxLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText("Workflow name")
        self.description = QLineEdit()
        self.description.setPlaceholderText("Short description")
        row.addWidget(self.name, 1)
        row.addWidget(self.description, 2)
        editor.addLayout(row)

        self.table = make_table(["#", "Step", "Value", "Timeout (ms)"])
        self.table.setMinimumHeight(170)
        editor.addWidget(self.table, 1)

        add_row = QHBoxLayout()
        self.kind = QComboBox()
        for kind in STEP_KINDS:
            self.kind.addItem(STEP_LABELS[kind], kind)
        self.value = QLineEdit()
        self.value.setPlaceholderText("Selector, text, milliseconds or extract keys")
        self.step_timeout = QSpinBox()
        self.step_timeout.setRange(100, 120000)
        self.step_timeout.setValue(10000)
        self.step_timeout.setSuffix(" ms")
        add_btn = QPushButton("Add step")
        add_btn.clicked.connect(self._add_step)
        add_row.addWidget(self.kind)
        add_row.addWidget(self.value, 1)
        add_row.addWidget(self.step_timeout)
        add_row.addWidget(add_btn)
        editor.addLayout(add_row)

        edit_row = QHBoxLayout()
        up = QPushButton("Move up")
        up.clicked.connect(lambda: self._move(-1))
        down = QPushButton("Move down")
        down.clicked.connect(lambda: self._move(1))
        remove = QPushButton("Remove step")
        remove.setProperty("variant", "danger")
        remove.clicked.connect(self._remove_step)
        edit_row.addWidget(up)
        edit_row.addWidget(down)
        edit_row.addWidget(remove)
        edit_row.addStretch(1)
        editor.addLayout(edit_row)
        splitter.addWidget(right)
        splitter.setSizes([240, 760])
        layout.addWidget(splitter, 3)

        run = Section("Run session", "Only approved hosts are loaded. Interaction steps are not supported.")
        run_row = QHBoxLayout()
        self.url = QLineEdit()
        self.url.setPlaceholderText("https://staging.example.com/page")
        self.start_btn = QPushButton("Start")
        self.start_btn.setProperty("variant", "primary")
        self.start_btn.clicked.connect(self._run)
        self.pause_btn = QPushButton("Pause")
        self.pause_btn.clicked.connect(lambda: self._pause(True))
        self.resume_btn = QPushButton("Resume")
        self.resume_btn.clicked.connect(lambda: self._pause(False))
        self.stop_btn = QPushButton("Stop")
        self.stop_btn.clicked.connect(self._stop)
        self.stop_all_btn = QPushButton("Stop all")
        self.stop_all_btn.setProperty("variant", "danger")
        self.stop_all_btn.clicked.connect(self._stop_all)
        run_row.addWidget(self.url, 1)
        for button in (self.start_btn, self.pause_btn, self.resume_btn,
                       self.stop_btn, self.stop_all_btn):
            run_row.addWidget(button)
        run.body.addLayout(run_row)
        layout.addWidget(run, 1)

        bottom = QHBoxLayout()
        self.sessions = make_table(["State", "Workflow", "URL", "Progress", "Started", "Error"])
        self.sessions.setMinimumHeight(130)
        bottom.addWidget(self.sessions, 1)
        self.preview = QLabel("Live preview")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setFixedSize(320, 180)
        self.preview.setStyleSheet(
            f"border: 1px solid {colors()['border']}; border-radius: 10px;"
            f"color: {colors()['muted']};")
        bottom.addWidget(self.preview, 0)
        layout.addLayout(bottom, 2)

        self._timer = QTimer(self)
        self._timer.setInterval(1200)
        self._timer.timeout.connect(self._refresh_sessions)
        self._timer.start()
        self._new()
        self.refresh()

    # ------------------------------------------------------------------- lists
    def refresh(self) -> None:
        self._rows = self.ctx.db.list_workflows()
        current_id = self.current.id if self.current else 0
        self.list.blockSignals(True)
        self.list.clear()
        for row in self._rows:
            item = QListWidgetItem(f"{row.name}\n{row.updated_at[:10]}")
            item.setData(Qt.UserRole, row.id)
            self.list.addItem(item)
            if row.id == current_id:
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        self._refresh_sessions()

    def _select_row(self, index: int) -> None:
        if index < 0 or index >= len(self._rows):
            return
        row = self._rows[index]
        self.current = Workflow(id=row.id, name=row.name, description=row.description,
                                steps=workflow_from_json(row.steps_json), updated_at=row.updated_at)
        self._populate()

    def _populate(self) -> None:
        workflow = self.current or template_workflow()
        self.name.setText(workflow.name)
        self.description.setText(workflow.description)
        self.table.setRowCount(len(workflow.steps))
        for index, step in enumerate(workflow.steps):
            self.table.setItem(index, 0, cell(index + 1))
            self.table.setItem(index, 1, cell(STEP_LABELS.get(step.kind, step.kind)))
            self.table.setItem(index, 2, cell(step.value or "—"))
            self.table.setItem(index, 3, cell(step.timeout_ms))

    def _new(self) -> None:
        self.current = template_workflow()
        self.list.clearSelection()
        self.name.setFocus()
        self._populate()

    def _collect(self) -> Workflow:
        workflow = self.current or template_workflow()
        workflow.name = self.name.text().strip()
        workflow.description = self.description.text().strip()
        return workflow

    def _save(self) -> None:
        workflow = self._collect()
        errors = validate_workflow(workflow)
        if errors:
            QMessageBox.warning(self, "Workflow needs attention", "\n".join(errors))
            return
        steps_json = json.dumps([s.to_dict() for s in workflow.steps])
        workflow.id = self.ctx.db.save_workflow(
            workflow.name, steps_json, workflow.description,
            workflow.id or None)
        self.current = workflow
        self.refresh()
        show_toast(self.window(), "Workflow saved", "ok")

    def _delete(self) -> None:
        if not self.current or not self.current.id:
            return
        if QMessageBox.question(self, "Delete workflow",
                                f"Delete “{self.current.name}”?") != QMessageBox.Yes:
            return
        self.ctx.db.delete_workflow(self.current.id)
        self.current = None
        self._new()
        self.refresh()
        show_toast(self.window(), "Workflow deleted", "ok")

    # ------------------------------------------------------------------- steps
    def _add_step(self) -> None:
        if self.current is None:
            self._new()
        kind = str(self.kind.currentData())
        step = WorkflowStep(kind, self.value.text().strip(), self.step_timeout.value())
        self.current.steps.append(step)
        self._populate()
        self.value.clear()

    def _selected_step(self) -> int:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        return rows[0].row() if rows else -1

    def _remove_step(self) -> None:
        index = self._selected_step()
        if self.current is None or index < 0 or index >= len(self.current.steps):
            return
        del self.current.steps[index]
        self._populate()

    def _move(self, delta: int) -> None:
        index = self._selected_step()
        if self.current is None:
            return
        target = index + delta
        if index < 0 or not (0 <= target < len(self.current.steps)):
            return
        steps = self.current.steps
        steps[index], steps[target] = steps[target], steps[index]
        self._populate()
        self.table.selectRow(target)

    # -------------------------------------------------------------------- runs
    def _run(self) -> None:
        workflow = self._collect()
        errors = validate_workflow(workflow)
        if errors:
            QMessageBox.warning(self, "Workflow needs attention", "\n".join(errors))
            return
        try:
            url = normalize_url(self.url.text())
        except ValueError as exc:
            show_toast(self.window(), str(exc), "warn")
            return
        host = host_of(url) or ""
        if not self.ctx.db.is_allowed(host):
            if QMessageBox.question(
                self, "Confirm authorisation",
                f"Only test sites you own or are authorised to test.\n\n"
                f"Confirm you may run browser checks against {host}?",
            ) != QMessageBox.Yes:
                return
            self.ctx.db.add_allowed_site(host, host)
        if len(self.ctx.sessions.active()) >= self.ctx.settings.qa_max_parallel:
            show_toast(self.window(),
                       f"Concurrency limit reached ({self.ctx.settings.qa_max_parallel} sessions)",
                       "warn")
            return

        session = self.ctx.sessions.create(workflow.name, url)
        session.state = "running"
        session.started_at = fmt_time_now()
        session.progress = "Starting browser…"
        run_id = self.ctx.db.start_qa_run(url, kind="workflow", workflow_name=workflow.name)
        settings = self.ctx.settings

        def factory(worker):
            return self._execute(worker, session, workflow, url, settings)

        worker = self.ctx.tasks.submit(
            factory, on_done=lambda result: self._done(session, run_id, result),
            on_error=lambda message: self._failed(session, run_id, message),
            on_progress=self._progress)
        self.ctx.sessions.attach_worker(session.id, worker)
        self._refresh_sessions()

    async def _execute(self, worker, session, workflow, url, settings):
        allowed = [host for host, _ in self.ctx.db.allowed_sites()]
        runner = QaRunner(headless=settings.qa_headless, screenshot_dir=paths.screenshots_dir())
        async with runner:
            return await runner.run_workflow(
                workflow, url,
                allowed_hosts=allowed,
                viewport=(settings.qa_viewport_width, settings.qa_viewport_height),
                timeout_ms=int(settings.qa_timeout_s * 1000),
                should_stop=worker.stop_requested.is_set,
                paused=lambda: session.paused,
                preview=(lambda data: worker.progress.emit(("preview", data, session.id)))
                if settings.workflow_preview else None,
                on_step=lambda text: worker.progress.emit(("step", text, session.id)),
            )

    def _progress(self, payload) -> None:
        kind, value, session_id = payload
        if kind == "preview":
            pix = QPixmap()
            if pix.loadFromData(value, "PNG"):
                self.preview.setPixmap(pix.scaled(self.preview.size(), Qt.KeepAspectRatio,
                                                  Qt.SmoothTransformation))
        elif kind == "step":
            self.ctx.sessions.update(int(session_id), progress=str(value))

    def _done(self, session, run_id: int, result: QaResult) -> None:
        self.ctx.db.finish_qa_run(
            run_id, status=result.status, ok=result.ok, title=result.title,
            http_status=result.http_status, console_errors=result.console_errors,
            duration_ms=result.duration_ms, screenshot_path=result.screenshot,
            error=result.error)
        self.ctx.sessions.finish(session.id, result.status, result.error, result.screenshot)
        self._refresh_sessions()
        if result.ok:
            show_toast(self.window(), f"{session.workflow_name}: passed in {fmt_ms(result.duration_ms)}", "ok")
        else:
            show_toast(self.window(), f"{session.workflow_name}: {result.status} — {result.error}", "error")

    def _failed(self, session, run_id: int, message: str) -> None:
        self.ctx.db.finish_qa_run(run_id, status="error", ok=False, error=message)
        self.ctx.sessions.finish(session.id, "error", message)
        self._refresh_sessions()
        show_toast(self.window(), f"Workflow failed: {message}", "error")

    def _refresh_sessions(self) -> None:
        sessions = self.ctx.sessions.all()
        self.sessions.setRowCount(len(sessions))
        c = colors()
        for index, session in enumerate(sessions):
            color = {"passed": c["ok"], "failed": c["err"], "error": c["err"],
                     "blocked": c["warn"], "cancelled": c["muted"],
                     "paused": c["warn"]}.get(session.state, c["accent"])
            first = cell(session.state, color)
            first.setData(Qt.UserRole, session.id)
            self.sessions.setItem(index, 0, first)
            self.sessions.setItem(index, 1, cell(session.workflow_name))
            self.sessions.setItem(index, 2, cell(session.url))
            self.sessions.setItem(index, 3, cell(session.progress))
            self.sessions.setItem(index, 4, cell(fmt_time(session.started_at)))
            self.sessions.setItem(index, 5, cell(session.error[:70] if session.error else "—"))

    def _selected_session(self):
        rows = self.sessions.selectionModel().selectedRows() if self.sessions.selectionModel() else []
        if not rows:
            active = self.ctx.sessions.active()
            return active[0] if active else None
        item = self.sessions.item(rows[0].row(), 0)
        return self.ctx.sessions.get(int(item.data(Qt.UserRole))) if item else None

    def _pause(self, paused: bool) -> None:
        session = self._selected_session()
        if session is None:
            return
        self.ctx.sessions.pause(session.id, paused)
        self._refresh_sessions()

    def _stop(self) -> None:
        session = self._selected_session()
        if session is not None:
            self.ctx.sessions.stop(session.id)
            self._refresh_sessions()

    def _stop_all(self) -> None:
        count = self.ctx.sessions.stop_all()
        show_toast(self.window(), f"Stopping {count} session(s)…", "warn")
        self._refresh_sessions()


def fmt_time_now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat(timespec="seconds")
