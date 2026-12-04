"""Update settings panel: check, download, verify and install GitHub releases."""

from __future__ import annotations

import sys
from pathlib import Path

import aiohttp
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QHBoxLayout, QLabel, QMessageBox,
    QPlainTextEdit, QProgressBar, QPushButton, QVBoxLayout, QWidget,
)

from . import paths, updater
from .context import AppContext
from .ui_widgets import show_toast
from .version import __version__


class UpdatePanel(QWidget):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._check: updater.UpdateCheck | None = None
        self._download_path: Path | None = None
        self._busy = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        row = QHBoxLayout()
        self.current_label = QLabel(f"Installed version: v{__version__}")
        self.current_label.setObjectName("Metric")
        row.addWidget(self.current_label)
        row.addStretch(1)
        row.addWidget(QLabel("Channel"))
        self.channel = QComboBox()
        self.channel.addItem("Stable", "stable")
        self.channel.addItem("Pre-release", "prerelease")
        self.channel.currentIndexChanged.connect(self._persist)
        row.addWidget(self.channel)
        layout.addLayout(row)

        row2 = QHBoxLayout()
        self.auto = QCheckBox("Check automatically on startup")
        self.auto.stateChanged.connect(self._persist)
        row2.addWidget(self.auto)
        row2.addStretch(1)
        self.check_btn = QPushButton("Check for updates")
        self.check_btn.setProperty("variant", "primary")
        self.check_btn.clicked.connect(lambda: self.check(silent=False))
        row2.addWidget(self.check_btn)
        layout.addLayout(row2)

        self.status = QLabel("Not checked yet.")
        self.status.setObjectName("Muted")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(True)
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

        self.notes = QPlainTextEdit()
        self.notes.setReadOnly(True)
        self.notes.setMaximumHeight(130)
        self.notes.setVisible(False)
        layout.addWidget(self.notes)

        actions = QHBoxLayout()
        self.download_btn = QPushButton("Download update")
        self.download_btn.setVisible(False)
        self.download_btn.clicked.connect(self._download)
        self.install_btn = QPushButton("Install update")
        self.install_btn.setProperty("variant", "primary")
        self.install_btn.setVisible(False)
        self.install_btn.clicked.connect(self._install)
        self.page_btn = QPushButton("Release notes")
        self.page_btn.setVisible(False)
        self.page_btn.clicked.connect(self._open_page)
        self.restart_btn = QPushButton("Restart")
        self.restart_btn.setVisible(False)
        self.restart_btn.clicked.connect(self._restart)
        actions.addWidget(self.download_btn)
        actions.addWidget(self.install_btn)
        actions.addWidget(self.page_btn)
        actions.addWidget(self.restart_btn)
        actions.addStretch(1)
        layout.addLayout(actions)

        self.load()

    # ------------------------------------------------------------------ config
    def load(self) -> None:
        settings = self.ctx.settings
        index = self.channel.findData(settings.update_channel)
        self.channel.setCurrentIndex(max(0, index))
        self.auto.setChecked(settings.auto_check_updates)
        self.current_label.setText(f"Installed version: v{__version__}")

    def _persist(self) -> None:
        settings = self.ctx.settings
        settings.update_channel = str(self.channel.currentData())
        settings.auto_check_updates = self.auto.isChecked()
        self.ctx.settings_manager.save(settings)

    # ------------------------------------------------------------------- check
    def check(self, silent: bool = False) -> None:
        if self._busy:
            return
        self._busy = True
        self.check_btn.setEnabled(False)
        self.status.setText("Checking GitHub releases…")
        settings = self.ctx.settings

        async def work(worker):
            return await updater.check_for_update(
                settings.update_repo, settings.update_channel, __version__, timeout=15)

        self.ctx.tasks.submit(work, on_done=lambda result: self._checked(result, silent),
                              on_error=self._check_failed)

    def _checked(self, result: updater.UpdateCheck, silent: bool) -> None:
        self._busy = False
        self.check_btn.setEnabled(True)
        self._check = result
        self.download_btn.setVisible(False)
        self.install_btn.setVisible(False)
        self.restart_btn.setVisible(bool(self._download_path))
        if result.error:
            self.status.setText(f"Update check failed: {result.error}")
            if not silent:
                show_toast(self.window(), "Update check failed", "error")
            return
        if result.release is None:
            self.status.setText(f"Up to date on the {result.channel} channel (v{__version__}).")
            self.notes.setVisible(False)
            self.page_btn.setVisible(False)
            if not silent:
                show_toast(self.window(), "You are up to date", "ok")
            return
        release = result.release
        self.status.setText(
            f"Update available: v{release.version} ({'pre-release' if release.prerelease else 'stable'}) "
            f"· published {release.published_at[:10] or 'unknown'}")
        self.notes.setPlainText(release.notes or "No release notes provided.")
        self.notes.setVisible(True)
        self.page_btn.setVisible(True)
        self.download_btn.setVisible(True)
        if not silent:
            show_toast(self.window(), f"Nexora Studio v{release.version} is available", "info")

    def _check_failed(self, message: str) -> None:
        self._busy = False
        self.check_btn.setEnabled(True)
        self.status.setText(f"Update check failed: {message}")

    # ---------------------------------------------------------------- download
    def _download(self) -> None:
        if self._check is None or self._check.release is None or self._busy:
            return
        asset = updater.installer_asset(self._check.release)
        if asset is None:
            self.status.setText("This release has no downloadable Windows asset.")
            return
        target_dir = paths.app_data_dir() / "updates" / self._check.release.version
        target = target_dir / asset.name
        self._busy = True
        self.download_btn.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setValue(0)
        self.status.setText(f"Downloading {asset.name}…")

        def on_progress(value) -> None:
            done, total = value
            if total:
                self.progress.setValue(int(done * 100 / total))
                self.status.setText(
                    f"Downloading {asset.name}… {done / 1048576:.1f} / {total / 1048576:.1f} MB")

        async def work(worker):
            path = await updater.download_asset(
                asset, target,
                progress=lambda done, total: worker.progress.emit((done, total)),
                timeout=900,
            )
            signature = "not configured"
            key = self.ctx.settings.update_public_key
            if key:
                sig_asset = self._check.release.asset(asset.name + ".sig")
                if sig_asset is None:
                    raise RuntimeError("this release has no signature file; refusing the update")
                async with aiohttp.ClientSession() as session:
                    async with session.get(sig_asset.url) as resp:
                        if resp.status != 200:
                            raise RuntimeError("could not download the signature")
                        signature_bytes = await resp.read()
                if not updater.verify_signature(path, signature_bytes, key):
                    path.unlink(missing_ok=True)
                    raise RuntimeError("publisher signature verification failed")
                signature = "verified (Ed25519)"
            return path, signature

        self.ctx.tasks.submit(work, on_done=self._downloaded, on_error=self._download_failed,
                              on_progress=on_progress)

    def _downloaded(self, payload) -> None:
        path, signature = payload
        self._busy = False
        self._download_path = Path(path)
        self.progress.setVisible(False)
        self.download_btn.setEnabled(True)
        self.download_btn.setVisible(False)
        self.install_btn.setVisible(True)
        self.restart_btn.setVisible(True)
        self.status.setText(
            f"Downloaded and SHA-256 verified · signature: {signature}. Ready to install.")
        show_toast(self.window(), "Update downloaded and verified", "ok")

    def _download_failed(self, message: str) -> None:
        self._busy = False
        self.download_btn.setEnabled(True)
        self.progress.setVisible(False)
        self.status.setText(f"Download failed: {message}")
        show_toast(self.window(), f"Update download failed: {message}", "error")

    # ----------------------------------------------------------------- install
    def _install(self) -> None:
        if self._download_path is None or not self._download_path.exists():
            return
        if sys.platform != "win32":
            self.status.setText("Automatic installation is only supported in the Windows build.")
            return
        if QMessageBox.question(
            self, "Install update",
            "Nexora will back up the database and settings, then close and run the installer.\n\n"
            "Continue?",
        ) != QMessageBox.Yes:
            return
        try:
            backup = updater.backup_user_data(
                paths.app_data_dir(), paths.app_data_dir() / "backups")
            self.status.setText(f"Data backed up to {backup}. Starting installer…")
            updater.launch_installer(self._download_path)
        except Exception as exc:  # noqa: BLE001
            self.status.setText(f"Installer could not start: {exc}")
            show_toast(self.window(), f"Install failed: {exc}", "error")
            return
        self.ctx.tasks.stop_all()
        self.ctx.db.close()
        QApplication.instance().quit()

    def _restart(self) -> None:
        import subprocess

        if getattr(sys, "frozen", False):
            subprocess.Popen([sys.executable])
        else:
            subprocess.Popen([sys.executable, str(Path(__file__).resolve().parent.parent / "main.py")])
        self.ctx.tasks.stop_all()
        self.ctx.db.close()
        QApplication.instance().quit()

    def _open_page(self) -> None:
        if self._check is not None and self._check.release is not None:
            QDesktopServices.openUrl(QUrl(self._check.release.html_url))
