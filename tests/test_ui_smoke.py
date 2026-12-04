"""Qt smoke tests: construct every page and exercise the crash-prone paths.

Runs in CI (Windows, real PySide6). Skipped on machines without Qt.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from nexora.config import SettingsManager  # noqa: E402
from nexora.context import AppContext  # noqa: E402
from nexora.security import CredentialStore  # noqa: E402
from nexora.storage import Database  # noqa: E402
from nexora.system_stats import SystemSampler  # noqa: E402
from nexora.worker import TaskManager  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def build_context(tmp_path) -> AppContext:
    manager = SettingsManager(tmp_path / "settings.json")
    manager.load()
    return AppContext(
        db=Database(tmp_path / "smoke.db"),
        settings_manager=manager,
        credentials=CredentialStore(),
        sampler=SystemSampler(),
        tasks=TaskManager(),
    )


def test_main_window_and_all_pages_construct(qapp, tmp_path):
    from nexora.ui_main_window import MainWindow

    ctx = build_context(tmp_path)
    window = MainWindow(ctx)
    try:
        assert len(window.pages) == 6
        names = [type(page).__name__ for page in window.pages]
        assert names == ["DashboardPage", "ProxiesPage", "WorkflowsPage",
                         "QaPage", "LogsPage", "SettingsPage"]

        # Regression: v1.1.0 crashed here because enter_btn was never created.
        proxies = window.pages[1]
        assert proxies.enter_btn is not None
        assert proxies.remove_dead_btn is not None
        assert proxies.test_btn is not None
        proxies._set_busy(True)
        proxies._set_busy(False)
        proxies.refresh()

        # Every route must render without raising.
        for index in range(len(window.pages)):
            window.switch_page(index, animate=False)
            refresh = getattr(window.pages[index], "refresh", None)
            if callable(refresh):
                refresh()

        workflows = window.pages[2]
        assert workflows.current is not None
        workflows._new()
        workflows._add_step()
        workflows._save()

        settings = window.pages[-1]
        assert settings.updates is not None
        settings.updates.load()
    finally:
        window.close()


def test_proxy_input_dialog_constructs(qapp, tmp_path):
    from nexora.ui_pages import ProxyInputDialog

    ctx = build_context(tmp_path)
    try:
        dialog = ProxyInputDialog(ctx)
        assert dialog.protocol.count() >= 4
        assert dialog.text.toPlainText() == ""
    finally:
        ctx.db.close()
