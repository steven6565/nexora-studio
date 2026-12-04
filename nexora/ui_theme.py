"""Colour palettes and the global Qt stylesheet."""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

PALETTES = {
    "dark": {
        "bg": "#0e1116",
        "surface": "#151a21",
        "surface2": "#1d232c",
        "surface3": "#232b36",
        "border": "#2a323d",
        "text": "#e8edf5",
        "muted": "#8d99ab",
        "accent": "#4f8cff",
        "accent_hover": "#6aa0ff",
        "accent2": "#7c5cff",
        "ok": "#33c07f",
        "warn": "#efb24a",
        "err": "#f0605f",
        "selection": "#2b4f8f",
    },
    "light": {
        "bg": "#f4f6fb",
        "surface": "#ffffff",
        "surface2": "#eef2f8",
        "surface3": "#e4eaf3",
        "border": "#d9e1ec",
        "text": "#121822",
        "muted": "#5c687a",
        "accent": "#2f6fed",
        "accent_hover": "#1e5fdc",
        "accent2": "#6b46e5",
        "ok": "#128a52",
        "warn": "#a86a08",
        "err": "#cf2f2f",
        "selection": "#cfe0ff",
    },
}


def palette(name: str) -> dict[str, str]:
    return PALETTES.get(name, PALETTES["dark"])


def build_qss(name: str) -> str:
    c = palette(name)
    return f"""
    * {{ outline: none; }}
    QWidget {{
        background: transparent;
        color: {c['text']};
        font-family: "Segoe UI Variable", "Segoe UI", "Inter", "Noto Sans", sans-serif;
        font-size: 13px;
    }}
    QMainWindow, QWidget#Root {{ background: {c['bg']}; }}
    QFrame#Card {{
        background: {c['surface']};
        border: 1px solid {c['border']};
        border-radius: 14px;
    }}
    QFrame#Sidebar {{
        background: {c['surface']};
        border-right: 1px solid {c['border']};
    }}
    QFrame#Topbar {{ background: {c['bg']}; border-bottom: 1px solid {c['border']}; }}
    QLabel#AppName {{ font-size: 16px; font-weight: 700; letter-spacing: 0.4px; }}
    QLabel#AppTag {{ color: {c['muted']}; font-size: 11px; }}
    QLabel#H1 {{ font-size: 22px; font-weight: 700; }}
    QLabel#H2 {{ font-size: 15px; font-weight: 600; }}
    QLabel#Muted {{ color: {c['muted']}; }}
    QLabel#Small {{ color: {c['muted']}; font-size: 11px; }}
    QLabel#StatValue {{ font-size: 26px; font-weight: 700; }}
    QLabel#Metric {{ font-size: 12px; font-weight: 600; }}

    QPushButton {{
        background: {c['surface2']};
        color: {c['text']};
        border: 1px solid {c['border']};
        border-radius: 8px;
        padding: 7px 14px;
        font-weight: 600;
    }}
    QPushButton:hover {{ border-color: {c['accent']}; }}
    QPushButton:pressed {{ background: {c['surface3']}; }}
    QPushButton:disabled {{ color: {c['muted']}; background: {c['surface']}; }}
    QPushButton[variant="primary"] {{
        background: {c['accent']}; color: #ffffff; border: 1px solid {c['accent']};
    }}
    QPushButton[variant="primary"]:hover {{ background: {c['accent_hover']}; }}
    QPushButton[variant="danger"] {{
        background: transparent; color: {c['err']}; border: 1px solid {c['err']};
    }}
    QPushButton[variant="ghost"] {{
        background: transparent; border: 1px solid transparent; color: {c['muted']};
    }}
    QPushButton[variant="ghost"]:hover {{ color: {c['text']}; background: {c['surface2']}; }}
    QPushButton#Nav {{
        text-align: left; padding: 10px 14px; border-radius: 10px;
        background: transparent; border: 1px solid transparent; color: {c['muted']};
        font-weight: 600;
    }}
    QPushButton#Nav:hover {{ background: {c['surface2']}; color: {c['text']}; }}
    QPushButton#Nav:checked {{
        background: {c['surface2']}; color: {c['accent']};
        border: 1px solid {c['border']};
    }}

    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
        background: {c['surface2']};
        border: 1px solid {c['border']};
        border-radius: 8px;
        padding: 7px 10px;
        selection-background-color: {c['selection']};
    }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
        border-color: {c['accent']};
    }}
    QLineEdit:disabled, QComboBox:disabled {{ color: {c['muted']}; }}
    QComboBox::drop-down {{ border: none; width: 22px; }}
    QComboBox QAbstractItemView {{
        background: {c['surface2']}; border: 1px solid {c['border']};
        selection-background-color: {c['selection']}; outline: none;
    }}
    QCheckBox {{ spacing: 8px; }}
    QCheckBox::indicator {{
        width: 16px; height: 16px; border-radius: 4px;
        border: 1px solid {c['border']}; background: {c['surface2']};
    }}
    QCheckBox::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']}; }}

    QTableWidget {{
        background: {c['surface']};
        alternate-background-color: {c['surface']};
        border: 1px solid {c['border']};
        border-radius: 12px;
        gridline-color: {c['border']};
        selection-background-color: {c['selection']};
        selection-color: {c['text']};
    }}
    QTableWidget::item {{ padding: 6px 8px; border-bottom: 1px solid {c['border']}; }}
    QHeaderView::section {{
        background: {c['surface2']}; color: {c['muted']};
        border: none; border-bottom: 1px solid {c['border']};
        padding: 8px; font-weight: 700; font-size: 11px;
        text-transform: uppercase;
    }}
    QTableCornerButton::section {{ background: {c['surface2']}; border: none; }}

    QProgressBar {{
        background: {c['surface2']}; border: none; border-radius: 5px;
        height: 8px; text-align: center; color: transparent;
    }}
    QProgressBar::chunk {{ background: {c['accent']}; border-radius: 5px; }}

    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    QScrollBar::handle:vertical {{
        background: {c['surface3']}; border-radius: 4px; min-height: 28px;
    }}
    QScrollBar::handle:vertical:hover {{ background: {c['muted']}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
    QScrollBar::handle:horizontal {{
        background: {c['surface3']}; border-radius: 4px; min-width: 28px;
    }}

    QPlainTextEdit, QTextEdit {{
        background: {c['surface']}; border: 1px solid {c['border']};
        border-radius: 10px; padding: 8px;
        font-family: "Cascadia Mono", "Consolas", "DejaVu Sans Mono", monospace;
        font-size: 12px;
    }}
    QListWidget {{
        background: {c['surface2']}; border: 1px solid {c['border']};
        border-radius: 10px; padding: 4px;
    }}
    QListWidget::item {{ padding: 6px 8px; border-radius: 6px; }}
    QListWidget::item:selected {{ background: {c['selection']}; color: {c['text']}; }}

    QToolTip {{
        background: {c['surface3']}; color: {c['text']};
        border: 1px solid {c['border']}; padding: 6px; border-radius: 6px;
    }}
    QStatusBar {{ background: {c['surface']}; color: {c['muted']};
                  border-top: 1px solid {c['border']}; }}
    QSplitter::handle {{ background: {c['border']}; }}
    QMenu {{ background: {c['surface']}; border: 1px solid {c['border']}; padding: 4px; }}
    QMenu::item {{ padding: 6px 18px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {c['selection']}; }}
    """


def apply_theme(app: QApplication, name: str) -> None:
    c = palette(name)
    app.setStyle("Fusion")
    qpal = QPalette()
    qpal.setColor(QPalette.Window, QColor(c["bg"]))
    qpal.setColor(QPalette.WindowText, QColor(c["text"]))
    qpal.setColor(QPalette.Base, QColor(c["surface"]))
    qpal.setColor(QPalette.AlternateBase, QColor(c["surface2"]))
    qpal.setColor(QPalette.Text, QColor(c["text"]))
    qpal.setColor(QPalette.Button, QColor(c["surface2"]))
    qpal.setColor(QPalette.ButtonText, QColor(c["text"]))
    qpal.setColor(QPalette.Highlight, QColor(c["selection"]))
    qpal.setColor(QPalette.HighlightedText, QColor(c["text"]))
    qpal.setColor(QPalette.ToolTipBase, QColor(c["surface3"]))
    qpal.setColor(QPalette.ToolTipText, QColor(c["text"]))
    qpal.setColor(QPalette.PlaceholderText, QColor(c["muted"]))
    qpal.setColor(QPalette.Disabled, QPalette.Text, QColor(c["muted"]))
    qpal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(c["muted"]))
    app.setPalette(qpal)
    app.setStyleSheet(build_qss(name))
