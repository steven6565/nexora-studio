"""Main window: sidebar navigation, top bar, page stack, theme switching."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QSettings, QTimer, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel,
    QMainWindow, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)
from PySide6.QtWidgets import QStatusBar

from . import paths
from .context import AppContext
from .ui_pages import DashboardPage, LogsPage, ProxiesPage, QaPage, SettingsPage
from .ui_workflows import WorkflowsPage
from .ui_theme import apply_theme
from .ui_widgets import LogoWidget, NavButton, logo_pixmap, show_toast
from .version import APP_NAME, __version__


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx
        self._animation: QPropertyAnimation | None = None
        self._settings = QSettings("Nexora", "NexoraStudio")

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(logo_pixmap(256)))
        self.resize(1320, 840)
        self.setMinimumSize(1024, 660)

        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ------------------------------------------------------------- sidebar
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(232)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(14, 18, 14, 14)
        side.setSpacing(6)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        brand.addWidget(LogoWidget(38))
        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        name = QLabel("NEXORA")
        name.setObjectName("AppName")
        tag = QLabel("STUDIO")
        tag.setObjectName("AppTag")
        tag.setStyleSheet("letter-spacing: 3px;")
        brand_text.addWidget(name)
        brand_text.addWidget(tag)
        brand.addLayout(brand_text)
        brand.addStretch(1)
        side.addLayout(brand)
        side.addSpacing(18)

        self.stack = QStackedWidget()
        self.pages = [
            DashboardPage(ctx),
            ProxiesPage(ctx),
            WorkflowsPage(ctx),
            QaPage(ctx),
            LogsPage(ctx),
            SettingsPage(ctx),
        ]
        self.page_names = ["Dashboard", "Proxy Manager", "Workflows", "QA Runs",
                           "Activity Logs", "Settings"]
        for page in self.pages:
            self.stack.addWidget(page)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        glyphs = ["◉", "⇄", "⧉", "✓", "≡", "⚙"]
        self.nav_buttons: list[NavButton] = []
        for index, (glyph, label) in enumerate(zip(glyphs, self.page_names)):
            button = NavButton(glyph, label)
            button.clicked.connect(lambda _=False, i=index: self.switch_page(i))
            self._nav_group.addButton(button, index)
            side.addWidget(button)
            self.nav_buttons.append(button)
        side.addStretch(1)

        self.theme_button = QPushButton()
        self.theme_button.setProperty("variant", "ghost")
        self.theme_button.setCursor(Qt.PointingHandCursor)
        self.theme_button.clicked.connect(self._toggle_theme)
        side.addWidget(self.theme_button)
        version = QLabel(f"v{__version__} · local")
        version.setObjectName("AppTag")
        version.setAlignment(Qt.AlignCenter)
        side.addWidget(version)
        self._refresh_theme_button()

        outer.addWidget(sidebar)

        # ------------------------------------------------------------- content
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        topbar = QFrame()
        topbar.setObjectName("Topbar")
        topbar.setFixedHeight(58)
        top = QHBoxLayout(topbar)
        top.setContentsMargins(24, 0, 20, 0)
        top.setSpacing(12)
        self.page_title = QLabel(self.page_names[0])
        self.page_title.setObjectName("H2")
        top.addWidget(self.page_title)
        top.addStretch(1)
        self.mode_badge = QLabel("●  LOCAL ONLY")
        self.mode_badge.setStyleSheet(
            "color: #33c07f; border: 1px solid #2a323d; border-radius: 9px;"
            "padding: 2px 10px; font-size: 10px; font-weight: 700; letter-spacing: 1px;")
        top.addWidget(self.mode_badge)
        content_layout.addWidget(topbar)
        content_layout.addWidget(self.stack, 1)
        outer.addWidget(content, 1)

        self.setStatusBar(QStatusBar())
        self.statusBar().showMessage(
            f"Ready · database {paths.database_path().name} · data folder {paths.app_data_dir()}")

        settings_page = self.pages[-1]
        settings_page.theme_changed.connect(self._apply_theme_name)
        self.nav_buttons[0].setChecked(True)
        self.switch_page(0, animate=False)
        QTimer.singleShot(3000, self._startup_update_check)

        geometry = self._settings.value("window/geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)

    def _startup_update_check(self) -> None:
        page = self.pages[-1]
        panel = getattr(page, "updates", None)
        if panel is not None and self.ctx.settings.auto_check_updates:
            panel.check(silent=True)

    # ------------------------------------------------------------------ pages
    def switch_page(self, index: int, animate: bool = True) -> None:
        if index < 0 or index >= len(self.pages):
            return
        self.stack.setCurrentIndex(index)
        self.page_title.setText(self.page_names[index])
        for i, button in enumerate(self.nav_buttons):
            button.setChecked(i == index)
        page = self.pages[index]
        refresh = getattr(page, "refresh", None)
        if callable(refresh):
            try:
                refresh()
            except Exception:
                pass
        if animate and not self.ctx.settings.reduce_motion:
            self._fade_in(page)

    def _fade_in(self, page: QWidget) -> None:
        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        animation = QPropertyAnimation(effect, b"opacity", self)
        animation.setDuration(170)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QEasingCurve.OutCubic)
        animation.finished.connect(lambda: page.setGraphicsEffect(None))
        self._animation = animation
        animation.start()

    # ------------------------------------------------------------------ theme
    def _refresh_theme_button(self) -> None:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        current = getattr(app, "_nexora_theme", "dark") if app else "dark"
        self.theme_button.setText("◐   Switch to light" if current == "dark" else "◑   Switch to dark")

    def _toggle_theme(self) -> None:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        current = getattr(app, "_nexora_theme", "dark") if app else "dark"
        new_theme = "light" if current == "dark" else "dark"
        apply_theme(app, new_theme)
        app._nexora_theme = new_theme  # type: ignore[attr-defined]
        settings = self.ctx.settings
        settings.theme = new_theme
        self.ctx.settings_manager.save(settings)
        self._refresh_theme_button()
        for page in self.pages:
            refresh = getattr(page, "refresh", None) if not isinstance(page, SettingsPage) else None
            if callable(refresh):
                try:
                    refresh()
                except Exception:
                    pass
        show_toast(self, f"{new_theme.title()} theme applied", "info")

    def _apply_theme_name(self, name: str) -> None:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        resolved = name
        if name == "system":
            try:
                from PySide6.QtCore import Qt as QtNs

                scheme = app.styleHints().colorScheme()
                resolved = "light" if scheme == QtNs.ColorScheme.Light else "dark"
            except Exception:
                resolved = "dark"
        apply_theme(app, resolved)
        app._nexora_theme = resolved  # type: ignore[attr-defined]
        self._refresh_theme_button()

    # ------------------------------------------------------------------ close
    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        self._settings.setValue("window/geometry", self.saveGeometry())
        try:
            self.ctx.tasks.stop_all()
            self.ctx.db.close()
        except Exception:
            pass
        super().closeEvent(event)
