"""Application entry point and crash handling."""

from __future__ import annotations

import faulthandler
import os
import sys
import traceback

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from . import paths
from .config import SettingsManager
from .context import AppContext
from .logging_utils import configure_logging
from .security import CredentialStore
from .storage import Database
from .system_stats import SystemSampler
from .ui_main_window import MainWindow
from .ui_theme import apply_theme
from .ui_widgets import logo_pixmap
from .version import APP_NAME, ORG_NAME, __version__
from .worker import TaskManager

_CRASH_HANDLES: list = []


def _resolve_theme(name: str, app: QApplication) -> str:
    if name != "system":
        return name if name in ("dark", "light") else "dark"
    try:
        from PySide6.QtCore import Qt

        return "light" if app.styleHints().colorScheme() == Qt.ColorScheme.Light else "dark"
    except Exception:
        return "dark"


def _install_crash_handler(app: QApplication, log) -> None:
    crash_file = paths.logs_dir() / "crash.log"
    try:
        handle = crash_file.open("a", encoding="utf-8")
        _CRASH_HANDLES.append(handle)
        faulthandler.enable(file=handle, all_threads=True)
    except OSError:
        pass

    def hook(exc_type, exc, tb) -> None:
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        log.critical("unhandled exception", extra={"traceback": text})
        try:
            crash_file.write_text(text, encoding="utf-8")
        except OSError:
            pass
        try:
            QMessageBox.critical(
                None, "Nexora Studio — unexpected error",
                f"{exc_type.__name__}: {exc}\n\nDetails were written to:\n{crash_file}",
            )
        except Exception:
            pass

    sys.excepthook = hook


def main(argv: list[str] | None = None) -> int:
    bundled = paths.bundled_browsers_dir()
    if bundled is not None:
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(bundled))

    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName(ORG_NAME)
    app.setApplicationVersion(__version__)
    app.setWindowIcon(QIcon(logo_pixmap(256)))

    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Nexora.Studio.1")  # type: ignore[attr-defined]
        except Exception:
            pass

    log = configure_logging(paths.logs_dir())
    _install_crash_handler(app, log)

    settings_manager = SettingsManager()
    settings = settings_manager.load()
    resolved = _resolve_theme(settings.theme, app)
    apply_theme(app, resolved)
    app._nexora_theme = resolved  # type: ignore[attr-defined]

    try:
        db = Database(paths.database_path())
        recovered = db.recover_interrupted_runs()
        if recovered:
            log.warning("recovered interrupted QA runs", extra={"count": recovered})
    except Exception as exc:
        QMessageBox.critical(None, APP_NAME, f"Could not open the local database:\n{exc}")
        return 2

    ctx = AppContext(
        db=db,
        settings_manager=settings_manager,
        credentials=CredentialStore(),
        sampler=SystemSampler(),
        tasks=TaskManager(),
    )
    log.info("starting", extra={"version": __version__, "data_dir": str(paths.app_data_dir())})

    window = MainWindow(ctx)
    window.show()
    code = app.exec()
    log.info("stopped", extra={"exit_code": code})
    return code
