"""Application pages: dashboard, proxies, QA, logs, settings."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

from PySide6.QtCore import QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog,
    QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QProgressBar,
    QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget, QFrame,
)

from . import paths
from .config import Settings
from .context import AppContext
from .health import run_health
from .logging_utils import get_logger
from .models import ProxyCheckResult
from .proxy_checker import BatchProgress, check_batch
from .proxy_parser import ParseReport, export_lines, parse_any
from .qa_engine import QaResult, QaRunner, host_of, normalize_url
from .ui_common import cell, colors, fmt_ms, fmt_time, make_table
from .ui_updates import UpdatePanel
from .ui_widgets import PageHeader, Section, StatCard, show_toast
from .url_diagnostics import diagnose

log = get_logger("pages")


class DashboardPage(QWidget):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)

        layout.addWidget(PageHeader(
            "Dashboard",
            "Measured activity from this installation — no sample or estimated values.",
        ))

        grid = QGridLayout()
        grid.setSpacing(12)
        self.cards: dict[str, StatCard] = {}
        specs = [
            ("total", "Imported proxies", "—"),
            ("active", "Active proxies", "passed latest check"),
            ("inactive", "Inactive proxies", "failed latest check"),
            ("latency", "Average latency", "successful checks"),
            ("passed", "Tests passed", "finished QA runs"),
            ("failed", "Tests failed", "finished QA runs"),
            ("running", "Running tasks", "background jobs"),
            ("appmem", "App memory", "current process"),
        ]
        for index, (key, title, hint) in enumerate(specs):
            card = StatCard(title, "—", hint)
            self.cards[key] = card
            grid.addWidget(card, index // 4, index % 4)
        layout.addLayout(grid)

        row = QHBoxLayout()
        row.setSpacing(12)
        system = Section("System", "Live host telemetry, sampled every 2 seconds.")
        self.cpu_label = QLabel("CPU —")
        self.cpu_label.setObjectName("Metric")
        self.cpu_bar = QProgressBar()
        self.cpu_bar.setRange(0, 100)
        self.cpu_bar.setTextVisible(False)
        self.cpu_bar.setFixedHeight(8)
        system.add(self.cpu_label)
        system.add(self.cpu_bar)
        self.ram_label = QLabel("Memory —")
        self.ram_label.setObjectName("Metric")
        self.ram_bar = QProgressBar()
        self.ram_bar.setRange(0, 100)
        self.ram_bar.setTextVisible(False)
        self.ram_bar.setFixedHeight(8)
        system.add(self.ram_label)
        system.add(self.ram_bar)
        self.app_label = QLabel("Nexora Studio —")
        self.app_label.setObjectName("Small")
        system.add(self.app_label)
        row.addWidget(system, 1)

        recent = Section("Recent QA activity", "The six most recent finished runs.")
        self.recent_list = QListWidget()
        self.recent_list.setMinimumHeight(150)
        recent.add(self.recent_list)
        row.addWidget(recent, 1)
        layout.addLayout(row, 1)

        health = Section("System health",
                         "Database, network, browser engine and update service in one report.")
        self.health_label = QLabel("No health check run yet.")
        self.health_label.setObjectName("Small")
        self.health_label.setWordWrap(True)
        health.add(self.health_label)
        health_row = QHBoxLayout()
        self.health_btn = QPushButton("Run health check")
        self.health_btn.clicked.connect(self._run_health)
        health_row.addWidget(self.health_btn)
        health_row.addStretch(1)
        health.body.addLayout(health_row)
        layout.addWidget(health)

        self._timer = QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()

    def refresh(self) -> None:
        try:
            counts = self.ctx.db.counts()
            avg = self.ctx.db.average_latency()
            passed, failed = self.ctx.db.qa_counts()
        except Exception:
            log.exception("dashboard stats failed")
            return
        self.cards["total"].update_value(
            f"{counts.total:,}", f"{counts.checked:,} checked · {counts.unchecked:,} pending")
        self.cards["active"].update_value(
            f"{counts.active:,}", f"{self._pct(counts.active, counts.checked)}% of checked")
        self.cards["inactive"].update_value(
            f"{counts.inactive:,}", f"{self._pct(counts.inactive, counts.checked)}% of checked")
        self.cards["latency"].update_value(
            "—" if avg is None else f"{avg:,.0f} ms", "across successful checks")
        self.cards["passed"].update_value(f"{passed:,}", "all time")
        self.cards["failed"].update_value(f"{failed:,}", "all time")
        self.cards["running"].update_value(str(self.ctx.tasks.active), "background jobs")

        sample = self.ctx.sampler.sample()
        self.cards["appmem"].update_value(f"{sample.app_ram_mb:,.0f} MB", "this process")
        if sample.available:
            self.cpu_label.setText(f"CPU · {sample.cpu_percent:.0f}%")
            self.cpu_bar.setValue(int(sample.cpu_percent))
            self.ram_label.setText(
                f"Memory · {sample.ram_used_mb:,.0f} / {sample.ram_total_mb:,.0f} MB"
                f"  ({sample.ram_percent:.0f}%)")
            self.ram_bar.setValue(int(sample.ram_percent))
            self.app_label.setText(f"Nexora Studio process · {sample.app_ram_mb:,.1f} MB")
        else:
            self.cpu_label.setText("CPU · not available on this platform")
            self.ram_label.setText("Memory · not available on this platform")

        self.recent_list.clear()
        runs = self.ctx.db.list_qa_runs(6)
        if not runs:
            item = QListWidgetItem("No QA runs yet. Open QA Runs to test an approved site.")
            item.setForeground(QColor(colors()["muted"]))
            self.recent_list.addItem(item)
            return
        for run in runs:
            glyph = "✓" if run.ok else ("⊘" if run.status == "blocked" else "✕")
            text = f"{glyph}  {run.url}  ·  {run.status}  ·  {fmt_time(run.started_at)}"
            item = QListWidgetItem(text)
            item.setForeground(QColor(colors()["ok"] if run.ok else colors()["err"]))
            self.recent_list.addItem(item)

    def _run_health(self) -> None:
        self.health_btn.setEnabled(False)
        self.health_label.setText("Running health checks…")

        async def work(worker):
            return await run_health(self.ctx.db, self.ctx.sampler, self.ctx.settings,
                                    self.ctx.app_started_at)

        self.ctx.tasks.submit(work, on_done=self._health_done, on_error=self._health_failed)

    def _health_done(self, report) -> None:
        self.health_btn.setEnabled(True)
        c = colors()
        dot = {"ok": "●", "warn": "●", "error": "●"}[report.worst]
        failed = sum(1 for item in report.items if item.level == "error")
        warned = sum(1 for item in report.items if item.level == "warn")
        self.health_label.setText(
            f"{dot} {'Healthy' if report.overall_ok else 'Attention required'} — "
            f"{len(report.items)} checks, {failed} failed, {warned} warnings, "
            f"{report.duration_ms} ms")
        self.health_label.setStyleSheet(
            f"color: {c['ok'] if report.worst == 'ok' else (c['warn'] if report.worst == 'warn' else c['err'])};")
        box = QMessageBox(self)
        box.setWindowTitle("Health report")
        box.setTextFormat(Qt.PlainText)
        box.setText(report.text())
        box.exec()

    def _health_failed(self, message: str) -> None:
        self.health_btn.setEnabled(True)
        self.health_label.setText(f"Health check failed: {message}")

    @staticmethod
    def _pct(part: int, whole: int) -> str:
        return f"{part / whole * 100:.0f}" if whole else "0"


class ProxyInputDialog(QDialog):
    """Paste one line or a whole list; formats are detected per line."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.stats: tuple[int, int, int] | None = None
        self.setWindowTitle("Enter proxies")
        self.resize(640, 440)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        info = QLabel(
            "One proxy per line. Accepts host:port, scheme://user:pass@host:port, "
            "host:port:user:pass, CSV and NST gateway URLs. Duplicates are skipped.")
        info.setObjectName("Muted")
        info.setWordWrap(True)
        layout.addWidget(info)
        row = QHBoxLayout()
        row.addWidget(QLabel("Default protocol"))
        self.protocol = QComboBox()
        for label, value in (("Auto (HTTP)", "http"), ("HTTP", "http"),
                             ("HTTPS", "https"), ("SOCKS4", "socks4"), ("SOCKS5", "socks5")):
            self.protocol.addItem(label, value)
        row.addWidget(self.protocol)
        row.addStretch(1)
        layout.addLayout(row)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("203.0.113.10:8080\nhttp://alice:secret@198.51.100.7:3128")
        layout.addWidget(self.text, 1)
        self.status = QLabel("")
        self.status.setObjectName("Small")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        add = QPushButton("Add proxies")
        add.setProperty("variant", "primary")
        add.clicked.connect(self._add)
        buttons.addWidget(cancel)
        buttons.addWidget(add)
        layout.addLayout(buttons)

    def _add(self) -> None:
        content = self.text.toPlainText().strip()
        if not content:
            self.status.setText("Paste at least one proxy.")
            return
        report = parse_any(content, str(self.protocol.currentData())) or ParseReport()
        added, duplicates = self.ctx.db.add_proxies(
            report.proxies, source="manual entry", credential_store=self.ctx.credentials)
        self.ctx.db.record_import("manual entry", added, duplicates, len(report.errors))
        self.stats = (added, duplicates, len(report.errors))
        if added == 0:
            detail = "\n".join(f"{raw[:50]} — {reason}" for raw, reason in report.errors[:8])
            self.status.setText(f"No valid proxies found.\n{detail}")
            return
        self.accept()


class ProxiesPage(QWidget):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._worker = None
        self._map: dict[int, int] = {}
        self._total_to_check = 0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        header = PageHeader("Proxy Manager",
                             "Import, de-duplicate and diagnose HTTP, HTTPS, SOCKS4 and SOCKS5 proxies.")
        self.import_btn = QPushButton("Import")
        self.import_btn.clicked.connect(self._import)
        self.export_btn = QPushButton("Export")
        self.export_btn.clicked.connect(self._export)
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.setProperty("variant", "danger")
        self.delete_btn.clicked.connect(self._delete)
        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setProperty("variant", "ghost")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._stop)
        self.test_btn = QPushButton("Test selected")
        self.test_btn.setProperty("variant", "primary")
        self.test_btn.clicked.connect(lambda: self._test_selected(all_visible=False))
        self.test_all_btn = QPushButton("Test all")
        self.test_all_btn.clicked.connect(lambda: self._test_selected(all_visible=True))
        self.enter_btn = QPushButton("Enter proxies")
        self.enter_btn.clicked.connect(self._enter)
        self.remove_dead_btn = QPushButton("Remove dead")
        self.remove_dead_btn.clicked.connect(self._remove_dead)
        layout.addWidget(header)

        # Responsive action grid: wraps into two rows instead of clipping when
        # the window is narrow. Every button keeps its original handler.
        actions = QGridLayout()
        actions.setHorizontalSpacing(8)
        actions.setVerticalSpacing(8)
        action_buttons = [self.import_btn, self.enter_btn, self.test_btn, self.test_all_btn,
                          self.export_btn, self.remove_dead_btn, self.delete_btn, self.stop_btn]
        for index, button in enumerate(action_buttons):
            actions.addWidget(button, index // 4, index % 4)
        for column in range(4):
            actions.setColumnStretch(column, 1)
        layout.addLayout(actions)

        filters = QHBoxLayout()
        filters.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search host, source or country…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._debounce)
        self.status_filter = QComboBox()
        self.status_filter.addItems(["All statuses", "Active", "Inactive", "Unchecked"])
        self.status_filter.currentIndexChanged.connect(self.refresh)
        filters.addWidget(self.search, 1)
        filters.addWidget(self.status_filter)
        layout.addLayout(filters)

        self.table = make_table(
            ["Status", "Proxy", "Auth", "Exit IP", "Location", "ISP", "Latency", "Checked", "Source"])
        self.table.setSortingEnabled(False)
        layout.addWidget(self.table, 1)

        footer = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(8)
        self.summary = QLabel("")
        self.summary.setObjectName("Small")
        footer.addWidget(self.summary, 1)
        footer.addWidget(self.progress, 1)
        layout.addLayout(footer)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(250)
        self._refresh_timer.timeout.connect(self.refresh)
        self.refresh()

    # ------------------------------------------------------------------ import
    def _debounce(self) -> None:
        self._refresh_timer.start()

    def _status_value(self) -> str:
        return ["all", "active", "inactive", "unchecked"][self.status_filter.currentIndex()]

    def refresh(self) -> None:
        try:
            rows = self.ctx.db.list_proxies(search=self.search.text().strip(),
                                            status=self._status_value(), limit=3000) or []
        except Exception:
            log.exception("could not load proxies")
            self._rows = []
            return
        self._rows = rows
        c = colors()
        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            status_color = {"active": c["ok"], "inactive": c["err"], "unchecked": c["muted"]}[row.status]
            label = {"active": "● Active", "inactive": "● Inactive", "unchecked": "○ Unchecked"}[row.status]
            first = cell(label, status_color)
            first.setData(Qt.UserRole, row.id)
            self.table.setItem(index, 0, first)
            self.table.setItem(index, 1, cell(row.endpoint.safe_label() if row.username else f"{row.host}:{row.port}"))
            self.table.setItem(index, 2, cell("yes" if row.username else "no",
                                              c["text"] if row.username else c["muted"]))
            self.table.setItem(index, 3, cell(row.ip or "—"))
            location = ", ".join(x for x in (row.city, row.country) if x) or "—"
            self.table.setItem(index, 4, cell(location))
            self.table.setItem(index, 5, cell((row.isp[:34] + "…") if len(row.isp) > 35 else (row.isp or "—")))
            self.table.setItem(index, 6, cell(fmt_ms(row.latency_ms) if row.status == "active" else "—"))
            self.table.setItem(index, 7, cell(fmt_time(row.checked_at)))
            self.table.setItem(index, 8, cell(row.source or "—"))
        self.table.setUpdatesEnabled(True)
        counts = self.ctx.db.counts()
        last = self.ctx.db.last_import()
        invalid = f" · {last[2]:,} invalid last import" if last else ""
        self.summary.setText(
            f"{len(rows):,} shown · {counts.total:,} imported · {counts.active:,} active · "
            f"{counts.inactive:,} inactive · {counts.unchecked:,} unchecked{invalid}")

    def _selected_ids(self) -> list[int]:
        ids: list[int] = []
        for index in self.table.selectionModel().selectedRows():
            item = self.table.item(index.row(), 0)
            if item is not None:
                ids.append(int(item.data(Qt.UserRole)))
        return ids

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import proxies", "", "Proxy files (*.txt *.json *.csv);;All files (*)")
        if not path:
            return
        try:
            text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
        except OSError as exc:
            show_toast(self.window(), f"Could not read file: {exc}", "error")
            return
        report = parse_any(text, "http") or ParseReport()
        added, duplicates = self.ctx.db.add_proxies(
            report.proxies, source=Path(path).name, credential_store=self.ctx.credentials)
        for raw, reason in report.errors[:50]:
            log.warning("proxy import skipped", extra={"raw": raw[:120], "reason": reason})
        self.refresh()
        message = f"Imported {added:,} · {duplicates:,} already present · {len(report.errors):,} invalid"
        show_toast(self.window(), message, "ok" if added else "warn")
        if report.errors:
            sample = "\n".join(f"• {raw[:60]} — {reason}" for raw, reason in report.errors[:12])
            QMessageBox.information(self, "Import report",
                                    f"{message}\n\nFirst skipped lines:\n{sample}")

    def _export(self) -> None:
        rows = self.ctx.db.list_proxies(limit=100000)
        if not rows:
            show_toast(self.window(), "Nothing to export", "warn")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export proxies", "nexora-proxies.txt",
            "Text (*.txt);;JSON (*.json)")
        if not path:
            return
        fmt = "json" if path.lower().endswith(".json") else "text"
        content = export_lines([r.endpoint for r in rows], fmt=fmt)
        try:
            Path(path).write_text(content, encoding="utf-8")
        except OSError as exc:
            show_toast(self.window(), f"Export failed: {exc}", "error")
            return
        show_toast(self.window(), f"Exported {len(rows):,} proxies (passwords excluded)", "ok")

    def _delete(self) -> None:
        ids = self._selected_ids()
        if not ids:
            show_toast(self.window(), "Select one or more proxies first", "warn")
            return
        if QMessageBox.question(self, "Delete proxies",
                                f"Delete {len(ids)} proxy record(s) and their check history?") != QMessageBox.Yes:
            return
        for proxy_id in ids:
            row = next((r for r in self._rows if r.id == proxy_id), None)
            if row and row.credential_ref:
                self.ctx.credentials.delete_password(row.credential_ref)
        removed = self.ctx.db.delete_proxies(ids)
        self.refresh()
        show_toast(self.window(), f"Deleted {removed} record(s)", "ok")

    def _enter(self) -> None:
        dialog = ProxyInputDialog(self.ctx, self)
        if dialog.exec() == QDialog.Accepted and dialog.stats is not None:
            added, duplicates, invalid = dialog.stats
            self.refresh()
            show_toast(self.window(),
                       f"Added {added:,} · {duplicates:,} duplicates · {invalid:,} invalid",
                       "ok" if added else "warn")

    def _remove_dead(self) -> None:
        dead = self.ctx.db.dead_proxy_ids()
        if not dead:
            show_toast(self.window(), "No dead proxies recorded", "info")
            return
        if QMessageBox.question(
            self, "Remove dead proxies",
            f"Delete {len(dead)} proxies whose latest check failed?",
        ) != QMessageBox.Yes:
            return
        removed = self.ctx.db.delete_proxies(dead)
        self.refresh()
        show_toast(self.window(), f"Removed {removed} dead proxies", "ok")

    # -------------------------------------------------------------------- test
    def _test_selected(self, *, all_visible: bool) -> None:
        if self._worker is not None:
            show_toast(self.window(), "A check is already running", "warn")
            return
        rows = (self.ctx.db.list_proxies(limit=10000) if all_visible
                else [r for r in self._rows if r.id in set(self._selected_ids())])
        if not rows:
            show_toast(self.window(), "Select proxies first, or use Test visible", "warn")
            return
        settings = self.ctx.settings
        items: list[tuple[int, object, str | None]] = []
        for row in rows:
            password = None
            if row.has_password and row.credential_ref:
                password = self.ctx.credentials.get_password(row.credential_ref)
            items.append((row.id, row.endpoint, password))
        self._map = {}
        for table_row in range(self.table.rowCount()):
            item = self.table.item(table_row, 0)
            if item is not None:
                self._map[int(item.data(Qt.UserRole))] = table_row
        self._total_to_check = len(items)
        self.progress.setRange(0, len(items))
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self._set_busy(True)

        def factory(worker):
            return self._run_batch(worker, items, settings)

        self._worker = self.ctx.tasks.submit(
            factory, on_done=self._finished, on_error=self._failed,
            on_progress=self._progress_cb)

    async def _run_batch(self, worker, items, settings):
        stop = asyncio.Event()

        async def watch() -> None:
            while not stop.is_set():
                if worker.stop_requested.is_set():
                    stop.set()
                    return
                await asyncio.sleep(0.15)

        watcher = asyncio.create_task(watch())
        try:
            return await check_batch(
                items,
                timeout=settings.proxy_timeout_s,
                concurrency=settings.proxy_concurrency,
                check_url=settings.check_url,
                geo_enabled=settings.geo_enabled,
                progress=lambda progress: worker.progress.emit(progress),
                stop_event=stop,
            )
        finally:
            watcher.cancel()

    def _progress_cb(self, progress: BatchProgress) -> None:
        self.progress.setValue(progress.done)
        if progress.proxy_id is not None and progress.result is not None:
            self.ctx.db.record_check(progress.proxy_id, progress.result)
            self._update_row(progress.proxy_id, progress.result)

    def _update_row(self, proxy_id: int, result: ProxyCheckResult) -> None:
        row = self._map.get(proxy_id)
        if row is None or row >= self.table.rowCount():
            return
        c = colors()
        geo = result.geo
        if result.ok:
            self.table.item(row, 0).setText("● Active")
            self.table.item(row, 0).setForeground(QColor(c["ok"]))
        else:
            self.table.item(row, 0).setText("● Inactive")
            self.table.item(row, 0).setForeground(QColor(c["err"]))
            self.table.item(row, 0).setToolTip(result.error)
        self.table.item(row, 3).setText(result.ip or "—")
        self.table.item(row, 4).setText(
            ", ".join(x for x in ((geo.city if geo else ""), (geo.country if geo else "")) if x) or "—")
        self.table.item(row, 5).setText((geo.isp if geo else "") or "—")
        self.table.item(row, 6).setText(fmt_ms(result.latency_ms) if result.ok else "—")
        self.table.item(row, 7).setText(fmt_time(result.checked_at))

    def _finished(self, results) -> None:
        results = results or []
        active = sum(1 for _, result in results if result.ok)
        failed = len(results) - active
        stopped = self.progress.value() < self._total_to_check
        self._set_busy(False)
        self.progress.setVisible(False)
        self._worker = None
        suffix = " (stopped early)" if stopped else ""
        show_toast(self.window(), f"Checked {len(results):,}: {active:,} active · {failed:,} failed{suffix}",
                   "ok" if active else "warn")
        self.refresh()

    def _failed(self, message: str) -> None:
        self._worker = None
        self._set_busy(False)
        self.progress.setVisible(False)
        show_toast(self.window(), f"Check failed: {message}", "error")

    def _stop(self) -> None:
        if self._worker is not None:
            self._worker.request_stop()
            show_toast(self.window(), "Stopping after in-flight checks…", "warn")

    def _set_busy(self, busy: bool) -> None:
        for widget in (self.test_btn, self.test_all_btn, self.import_btn, self.delete_btn,
                       self.enter_btn, self.remove_dead_btn, self.export_btn,
                       self.search, self.status_filter):
            widget.setEnabled(not busy)
        self.stop_btn.setEnabled(busy)


class QaPage(QWidget):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._worker = None
        self._run_id: int | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        header = PageHeader("QA Runs",
                             "Browser checks for sites you own or are authorised to test.")
        self.run_btn = QPushButton("Run test")
        self.run_btn.setProperty("variant", "primary")
        self.run_btn.clicked.connect(self._run)
        self.diagnose_btn = QPushButton("Diagnose URL")
        self.diagnose_btn.clicked.connect(self._diagnose)
        header.add_action(self.diagnose_btn)
        header.add_action(self.run_btn)
        layout.addWidget(header)

        form = Section("Target", "The host must be approved before it can be loaded.")
        row = QHBoxLayout()
        self.url = QLineEdit()
        self.url.setPlaceholderText("https://your-site.example/path")
        self.url.returnPressed.connect(self._run)
        self.selector = QLineEdit()
        self.selector.setPlaceholderText("Optional CSS selector that must exist")
        row.addWidget(self.url, 3)
        row.addWidget(self.selector, 2)
        form.body.addLayout(row)
        meta = QHBoxLayout()
        self.meta_label = QLabel("")
        self.meta_label.setObjectName("Small")
        meta.addWidget(self.meta_label, 1)
        self.open_btn = QPushButton("Open screenshot")
        self.open_btn.setProperty("variant", "ghost")
        self.open_btn.setEnabled(False)
        self.open_btn.clicked.connect(self._open_selected_screenshot)
        meta.addWidget(self.open_btn)
        form.body.addLayout(meta)
        layout.addWidget(form)

        self.table = make_table(
            ["Started", "URL", "Status", "HTTP", "Title", "Console", "Duration", "Error"])
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.table.cellDoubleClicked.connect(lambda *_: self._open_selected_screenshot())
        layout.addWidget(self.table, 1)

        self._update_meta()
        self.refresh()

    def _update_meta(self) -> None:
        settings = self.ctx.settings
        sites = self.ctx.db.allowed_sites()
        self.meta_label.setText(
            f"{len(sites)} approved site(s) · viewport {settings.qa_viewport_width}×"
            f"{settings.qa_viewport_height} · timeout {settings.qa_timeout_s:g}s · "
            f"settle {settings.qa_wait_ms}ms · {'headless' if settings.qa_headless else 'visible'}")

    def refresh(self) -> None:
        c = colors()
        runs = self.ctx.db.list_qa_runs(300)
        self.table.setRowCount(len(runs))
        for index, run in enumerate(runs):
            color = c["ok"] if run.ok else (c["warn"] if run.status == "blocked" else c["err"])
            self.table.setItem(index, 0, cell(fmt_time(run.started_at)))
            self.table.setItem(index, 1, cell(run.url))
            self.table.setItem(index, 2, cell(run.status, color))
            self.table.setItem(index, 3, cell(run.http_status if run.http_status is not None else "—"))
            self.table.setItem(index, 4, cell(run.title[:60] if run.title else "—"))
            self.table.setItem(index, 5, cell(run.console_errors))
            self.table.setItem(index, 6, cell(fmt_ms(run.duration_ms)))
            err = cell(run.error[:80] if run.error else "—")
            err.setData(Qt.UserRole, run.screenshot_path)
            self.table.setItem(index, 7, err)
        self._update_meta()

    def _selection_changed(self) -> None:
        self.open_btn.setEnabled(bool(self._selected_screenshot()))

    def _selected_screenshot(self) -> str:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            return ""
        item = self.table.item(rows[0].row(), 7)
        return str(item.data(Qt.UserRole) or "") if item else ""

    def _open_selected_screenshot(self) -> None:
        path = self._selected_screenshot()
        if not path or not Path(path).exists():
            show_toast(self.window(), "No screenshot for this run", "warn")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _diagnose(self) -> None:
        try:
            url = normalize_url(self.url.text())
        except ValueError as exc:
            show_toast(self.window(), str(exc), "warn")
            return
        allowed = [host for host, _ in self.ctx.db.allowed_sites()]
        host = host_of(url) or ""
        if host not in allowed:
            show_toast(self.window(),
                       f"Approve {host} under Settings → Approved sites first", "warn")
            return
        self.diagnose_btn.setEnabled(False)
        self.diagnose_btn.setText("Diagnosing…")

        async def work(worker):
            return await diagnose(url, allowed)

        self.ctx.tasks.submit(work, on_done=self._diagnosed, on_error=self._diagnose_failed)

    def _diagnosed(self, result) -> None:
        self.diagnose_btn.setEnabled(True)
        self.diagnose_btn.setText("Diagnose URL")
        lines = [f"URL: {result.url}", f"Result: {result.label}"]
        if result.final_url:
            lines.append(f"Final URL: {result.final_url}")
        if result.status is not None:
            lines.append(f"HTTP status: {result.status}")
        lines.append(f"DNS: {'ok' if result.dns_ok else 'failed'} · TLS: {'ok' if result.tls_ok else 'n/a'}")
        if result.redirects:
            lines.append("Redirects: " + " → ".join(result.redirects[:6]))
        lines.append("")
        lines.append(result.message)
        if result.detail:
            lines.append("")
            lines.append(result.detail)
        box = QMessageBox(self)
        box.setWindowTitle("URL diagnosis")
        box.setTextFormat(Qt.PlainText)
        box.setText("\n".join(lines))
        if result.blocked:
            box.setIcon(QMessageBox.Warning)
            self.ctx.db.finish_qa_run(
                self.ctx.db.start_qa_run(result.url, kind="diagnosis"), status="blocked",
                ok=False, error=result.message)
        box.exec()

    def _diagnose_failed(self, message: str) -> None:
        self.diagnose_btn.setEnabled(True)
        self.diagnose_btn.setText("Diagnose URL")
        show_toast(self.window(), f"Diagnosis failed: {message}", "error")

    def _run(self) -> None:
        if self._worker is not None:
            show_toast(self.window(), "A test is already running", "warn")
            return
        try:
            url = normalize_url(self.url.text())
        except ValueError as exc:
            show_toast(self.window(), str(exc), "warn")
            return
        host = host_of(url) or ""
        if not self.ctx.db.is_allowed(host):
            answer = QMessageBox.question(
                self, "Confirm authorisation",
                f"Only test sites you own or are authorised to test.\n\n"
                f"Do you confirm you are authorised to run browser checks against {host}?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes:
                show_toast(self.window(), "Test cancelled — host not approved", "warn")
                return
            self.ctx.db.add_allowed_site(host, host)

        settings = self.ctx.settings
        run_id = self.ctx.db.start_qa_run(url)
        self._run_id = run_id
        self.run_btn.setEnabled(False)
        self.run_btn.setText("Running…")
        selector = self.selector.text().strip()

        def factory(worker):
            return self._run_check(worker, url, selector, settings)

        self._worker = self.ctx.tasks.submit(
            factory, on_done=self._done, on_error=self._error)

    async def _run_check(self, worker, url: str, selector: str, settings: Settings) -> QaResult:
        allowed = [host for host, _ in self.ctx.db.allowed_sites()]
        runner = QaRunner(headless=settings.qa_headless, screenshot_dir=paths.screenshots_dir())
        async with runner:
            return await runner.run_check(
                url,
                allowed_hosts=allowed,
                viewport=(settings.qa_viewport_width, settings.qa_viewport_height),
                timeout_ms=int(settings.qa_timeout_s * 1000),
                settle_ms=settings.qa_wait_ms,
                selector=selector,
                should_stop=worker.stop_requested.is_set,
            )

    def _persist(self, run_id: int, result: QaResult) -> None:
        self.ctx.db.finish_qa_run(
            run_id, status=result.status, ok=result.ok, title=result.title,
            http_status=result.http_status, console_errors=result.console_errors,
            duration_ms=result.duration_ms, screenshot_path=result.screenshot,
            error=result.error)

    def _done(self, result: QaResult) -> None:
        self._worker = None
        if getattr(self, "_run_id", None) is not None:
            self._persist(self._run_id, result)
            self._run_id = None
        self.run_btn.setEnabled(True)
        self.run_btn.setText("Run test")
        self.refresh()
        self.url.clear()
        if result.ok:
            show_toast(self.window(), f"Passed in {fmt_ms(result.duration_ms)} · “{result.title[:50]}”", "ok")
        else:
            show_toast(self.window(), f"{result.status}: {result.error or 'check failed'}", "error")

    def _error(self, message: str) -> None:
        self._worker = None
        if getattr(self, "_run_id", None) is not None:
            self.ctx.db.finish_qa_run(self._run_id, status="error", ok=False, error=message)
            self._run_id = None
        self.run_btn.setEnabled(True)
        self.run_btn.setText("Run test")
        show_toast(self.window(), message, "error")
        self.refresh()


class LogsPage(QWidget):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)
        header = PageHeader("Activity logs", "Structured JSON log, newest at the bottom. Credentials are redacted.")
        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh)
        folder_btn = QPushButton("Open folder")
        folder_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths.logs_dir()))))
        header.add_action(folder_btn)
        header.add_action(refresh_btn)
        layout.addWidget(header)
        self.path_label = QLabel(str(paths.logs_dir() / "nexora.log"))
        self.path_label.setObjectName("Small")
        self.path_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.path_label)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        layout.addWidget(self.view, 1)
        self._timer = QTimer(self)
        self._timer.setInterval(2500)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self.refresh()

    def refresh(self) -> None:
        path = paths.logs_dir() / "nexora.log"
        try:
            if not path.exists():
                self.view.setPlainText("No log file yet.")
                return
            with path.open("rb") as handle:
                handle.seek(0, os.SEEK_END)
                size = handle.tell()
                handle.seek(max(0, size - 400_000))
                chunk = handle.read().decode("utf-8", "replace")
        except OSError as exc:
            self.view.setPlainText(f"Could not read log: {exc}")
            return
        lines = []
        for raw in chunk.splitlines():
            try:
                entry = json.loads(raw)
                lines.append(
                    f"{str(entry.get('ts', ''))[11:19]}  {str(entry.get('level', '')):<7} "
                    f"{str(entry.get('logger', '')):<16} {entry.get('msg', '')}")
            except (json.JSONDecodeError, ValueError):
                lines.append(raw)
        text = "\n".join(lines[-4000:])
        scroll = self.view.verticalScrollBar()
        at_bottom = scroll.value() >= scroll.maximum() - 4
        self.view.setPlainText(text)
        if at_bottom:
            scroll.setValue(scroll.maximum())


class SettingsPage(QScrollArea):
    theme_changed = Signal(str)

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.viewport().setAutoFillBackground(False)

        content = QWidget()
        self.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        layout.addWidget(PageHeader("Settings", "Saved locally in your user profile."))

        appearance = Section("Appearance")
        form = QFormLayout()
        form.setSpacing(10)
        self.theme = QComboBox()
        self.theme.addItems(["dark", "light", "system"])
        form.addRow("Theme", self.theme)
        self.reduce_motion = QCheckBox("Reduce animations")
        form.addRow("", self.reduce_motion)
        appearance.body.addLayout(form)
        layout.addWidget(appearance)

        network = Section("Proxy diagnostics")
        form = QFormLayout()
        form.setSpacing(10)
        self.timeout = QDoubleSpinBox()
        self.timeout.setRange(1, 120)
        self.timeout.setSuffix(" s")
        self.timeout.setDecimals(1)
        form.addRow("Connection timeout", self.timeout)
        self.concurrency = QSpinBox()
        self.concurrency.setRange(1, 200)
        form.addRow("Concurrent checks", self.concurrency)
        self.check_url = QLineEdit()
        form.addRow("Check endpoint", self.check_url)
        self.geo = QCheckBox("Resolve exit IP country, city and ISP")
        form.addRow("", self.geo)
        network.body.addLayout(form)
        layout.addWidget(network)

        browser = Section("QA browser")
        form = QFormLayout()
        form.setSpacing(10)
        self.qa_timeout = QDoubleSpinBox()
        self.qa_timeout.setRange(5, 300)
        self.qa_timeout.setSuffix(" s")
        self.qa_timeout.setDecimals(1)
        form.addRow("Page timeout", self.qa_timeout)
        self.qa_wait = QSpinBox()
        self.qa_wait.setRange(0, 60000)
        self.qa_wait.setSuffix(" ms")
        form.addRow("Settle time", self.qa_wait)
        viewport = QHBoxLayout()
        self.vp_w = QSpinBox()
        self.vp_w.setRange(320, 3840)
        self.vp_h = QSpinBox()
        self.vp_h.setRange(240, 2160)
        viewport.addWidget(self.vp_w)
        viewport.addWidget(QLabel("×"))
        viewport.addWidget(self.vp_h)
        viewport.addStretch(1)
        form.addRow("Viewport", viewport)
        self.headless = QCheckBox("Run Chromium headless")
        form.addRow("", self.headless)
        self.parallel = QSpinBox()
        self.parallel.setRange(1, 4)
        form.addRow("Parallel checks", self.parallel)
        browser.body.addLayout(form)
        layout.addWidget(browser)

        sites = Section("Approved sites",
                        "Browser checks only run against hosts listed here. Approve only sites you own "
                        "or are authorised to test.")
        add_row = QHBoxLayout()
        self.site_input = QLineEdit()
        self.site_input.setPlaceholderText("example.com")
        add_btn = QPushButton("Approve")
        add_btn.clicked.connect(self._add_site)
        add_row.addWidget(self.site_input, 1)
        add_row.addWidget(add_btn)
        sites.body.addLayout(add_row)
        self.site_list = QListWidget()
        self.site_list.setMinimumHeight(120)
        sites.body.addWidget(self.site_list)
        remove_btn = QPushButton("Remove selected")
        remove_btn.setProperty("variant", "danger")
        remove_btn.clicked.connect(self._remove_site)
        sites.body.addWidget(remove_btn, 0, Qt.AlignLeft)
        layout.addWidget(sites)

        updates = Section("Application updates",
                          "Checks GitHub releases, verifies the download and installs on Windows.")
        self.updates = UpdatePanel(self.ctx)
        updates.add(self.updates)
        layout.addWidget(updates)

        data = Section("Data", f"Database, logs and screenshots live in {paths.app_data_dir()}")
        open_btn = QPushButton("Open data folder")
        open_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths.app_data_dir()))))
        data.body.addWidget(open_btn, 0, Qt.AlignLeft)
        self.keyring_label = QLabel("")
        self.keyring_label.setObjectName("Small")
        data.body.addWidget(self.keyring_label)
        layout.addWidget(data)

        actions = QHBoxLayout()
        actions.addStretch(1)
        save_btn = QPushButton("Save settings")
        save_btn.setProperty("variant", "primary")
        save_btn.clicked.connect(self._save)
        actions.addWidget(save_btn)
        layout.addLayout(actions)
        layout.addStretch(1)

        self.load()

    def load(self) -> None:
        s = self.ctx.settings
        self.theme.setCurrentText(s.theme)
        self.reduce_motion.setChecked(s.reduce_motion)
        self.timeout.setValue(s.proxy_timeout_s)
        self.concurrency.setValue(s.proxy_concurrency)
        self.check_url.setText(s.check_url)
        self.geo.setChecked(s.geo_enabled)
        self.qa_timeout.setValue(s.qa_timeout_s)
        self.qa_wait.setValue(s.qa_wait_ms)
        self.vp_w.setValue(s.qa_viewport_width)
        self.vp_h.setValue(s.qa_viewport_height)
        self.headless.setChecked(s.qa_headless)
        self.parallel.setValue(s.qa_max_parallel)
        self.refresh_sites()
        state = "available" if self.ctx.credentials.persistent else "unavailable — passwords kept in memory only"
        self.keyring_label.setText(f"OS keyring: {state}. Proxy passwords are never written to the database.")

    def refresh_sites(self) -> None:
        self.site_list.clear()
        for host, label in self.ctx.db.allowed_sites():
            item = QListWidgetItem(host if host == label or not label else f"{host}   —  {label}")
            item.setData(Qt.UserRole, host)
            self.site_list.addItem(item)

    def _add_site(self) -> None:
        raw = self.site_input.text().strip()
        if not raw:
            return
        host = host_of(raw) or host_of("https://" + raw) or raw.split("/")[0].strip().lower()
        host = host.lower().strip()
        if not host or " " in host:
            show_toast(self.window(), "Enter a hostname such as example.com", "warn")
            return
        self.ctx.db.add_allowed_site(host, host)
        self.site_input.clear()
        self.refresh_sites()

    def _remove_site(self) -> None:
        item = self.site_list.currentItem()
        if item is None:
            return
        self.ctx.db.remove_allowed_site(str(item.data(Qt.UserRole)))
        self.refresh_sites()

    def _save(self) -> None:
        s = Settings(
            theme=self.theme.currentText(),
            proxy_timeout_s=self.timeout.value(),
            proxy_concurrency=self.concurrency.value(),
            check_url=self.check_url.text().strip(),
            geo_enabled=self.geo.isChecked(),
            qa_timeout_s=self.qa_timeout.value(),
            qa_wait_ms=self.qa_wait.value(),
            qa_viewport_width=self.vp_w.value(),
            qa_viewport_height=self.vp_h.value(),
            qa_headless=self.headless.isChecked(),
            qa_max_parallel=self.parallel.value(),
            reduce_motion=self.reduce_motion.isChecked(),
            update_channel=self.ctx.settings.update_channel,
            auto_check_updates=self.ctx.settings.auto_check_updates,
            update_repo=self.ctx.settings.update_repo,
            update_public_key=self.ctx.settings.update_public_key,
            workflow_preview=self.ctx.settings.workflow_preview,
        ).sanitized()
        self.ctx.settings_manager.save(s)
        self.check_url.setText(s.check_url)
        self.theme_changed.emit(s.theme)
        show_toast(self.window(), "Settings saved", "ok")
