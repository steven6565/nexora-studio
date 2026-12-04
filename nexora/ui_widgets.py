"""Reusable widgets: logo, stat cards, section headers, toasts."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
    QVBoxLayout, QWidget,
)

from .ui_theme import palette


def _colors() -> dict[str, str]:
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    name = getattr(app, "_nexora_theme", "dark") if app else "dark"
    return palette(name)


def logo_pixmap(size: int = 128) -> QPixmap:
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)
    rect = QRectF(1, 1, size - 2, size - 2)
    path = QPainterPath()
    path.addRoundedRect(rect, size * 0.26, size * 0.26)
    grad = QLinearGradient(QPointF(0, 0), QPointF(size, size))
    grad.setColorAt(0, QColor("#4f8cff"))
    grad.setColorAt(1, QColor("#7c5cff"))
    painter.fillPath(path, QBrush(grad))

    pen_w = max(2.0, size * 0.075)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(255, 255, 255, 240))
    # stylised "N" as two vertical strokes plus a diagonal
    left = QRectF(size * 0.28, size * 0.27, pen_w, size * 0.46)
    right = QRectF(size * 0.72 - pen_w, size * 0.27, pen_w, size * 0.46)
    painter.drawRoundedRect(left, pen_w / 2, pen_w / 2)
    painter.drawRoundedRect(right, pen_w / 2, pen_w / 2)
    diag = QPainterPath()
    diag.moveTo(size * 0.28 + pen_w / 2, size * 0.27)
    diag.lineTo(size * 0.72 - pen_w / 2, size * 0.73)
    pen = QPen(QColor(255, 255, 255, 240))
    pen.setWidthF(pen_w)
    pen.setCapStyle(Qt.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(diag)
    painter.end()
    return pix


class LogoWidget(QWidget):
    def __init__(self, size: int = 40, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pix = logo_pixmap(max(32, size * 2))
        self.setFixedSize(size, size)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.drawPixmap(self.rect(), self._pix)
        painter.end()


class NavButton(QPushButton):
    def __init__(self, glyph: str, label: str, parent: QWidget | None = None) -> None:
        super().__init__(f"{glyph}   {label}", parent)
        self.setObjectName("Nav")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(40)


class StatCard(QFrame):
    def __init__(self, title: str, value: str = "—", hint: str = "",
                 accent: str | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.setMinimumHeight(104)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 13, 16, 13)
        layout.setSpacing(2)

        top = QHBoxLayout()
        self.title = QLabel(title.upper())
        self.title.setObjectName("Small")
        top.addWidget(self.title)
        top.addStretch(1)
        self.dot = QLabel("●")
        self.dot.setStyleSheet(f"color: {accent or _colors()['muted']}; font-size: 9px;")
        top.addWidget(self.dot)
        layout.addLayout(top)

        self.value = QLabel(value)
        self.value.setObjectName("StatValue")
        layout.addWidget(self.value)

        self.hint = QLabel(hint)
        self.hint.setObjectName("Small")
        layout.addWidget(self.hint)

    def update_value(self, value: str, hint: str | None = None) -> None:
        self.value.setText(value)
        if hint is not None:
            self.hint.setText(hint)


class Section(QFrame):
    def __init__(self, title: str, subtitle: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 16, 18, 16)
        outer.setSpacing(10)
        head = QVBoxLayout()
        head.setSpacing(2)
        self.title = QLabel(title)
        self.title.setObjectName("H2")
        head.addWidget(self.title)
        self.subtitle = QLabel(subtitle)
        self.subtitle.setObjectName("Small")
        self.subtitle.setVisible(bool(subtitle))
        self.subtitle.setWordWrap(True)
        head.addWidget(self.subtitle)
        outer.addLayout(head)
        self.body = QVBoxLayout()
        self.body.setSpacing(8)
        outer.addLayout(self.body)

    def add(self, widget: QWidget) -> None:
        self.body.addWidget(widget)


class PageHeader(QWidget):
    def __init__(self, title: str, subtitle: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 4)
        layout.setSpacing(12)
        text = QVBoxLayout()
        text.setSpacing(2)
        heading = QLabel(title)
        heading.setObjectName("H1")
        text.addWidget(heading)
        if subtitle:
            sub = QLabel(subtitle)
            sub.setObjectName("Muted")
            sub.setWordWrap(True)
            text.addWidget(sub)
        layout.addLayout(text, 1)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        layout.addLayout(self.actions)

    def add_action(self, widget: QWidget) -> None:
        self.actions.addWidget(widget)


class Badge(QLabel):
    def __init__(self, text: str, color: str | None = None, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        c = _colors()
        color = color or c["muted"]
        self.setStyleSheet(
            f"color: {color}; border: 1px solid {color}; border-radius: 9px;"
            "padding: 1px 8px; font-size: 11px; font-weight: 600;"
        )
        self.setAlignment(Qt.AlignCenter)


def add_shadow(widget: QWidget, blur: int = 28, alpha: int = 60) -> None:
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, 6)
    effect.setColor(QColor(0, 0, 0, alpha))
    widget.setGraphicsEffect(effect)


def show_toast(window: QWidget, text: str, kind: str = "info", ms: int = 3200) -> None:
    c = _colors()
    color = {"info": c["accent"], "ok": c["ok"], "warn": c["warn"], "error": c["err"]}.get(kind, c["accent"])
    label = QLabel(text, window)
    label.setWordWrap(True)
    label.setStyleSheet(
        f"background: {c['surface3']}; color: {c['text']}; border: 1px solid {color};"
        "border-left: 4px solid " + color + "; border-radius: 10px; padding: 10px 16px;"
        "font-weight: 600;"
    )
    label.setMaximumWidth(min(560, max(280, window.width() - 80)))
    label.adjustSize()
    x = max(16, (window.width() - label.width()) // 2)
    y = window.height() - label.height() - 34
    label.move(x, y)
    label.show()
    label.raise_()
    QTimer.singleShot(ms, label.deleteLater)
