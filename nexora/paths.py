"""Filesystem locations that work both from source and inside a PyInstaller bundle."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .version import APP_ID


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_path(*parts: str) -> Path:
    """Path to a bundled read-only resource (assets/...)."""
    if is_frozen():
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    else:
        base = Path(__file__).resolve().parent.parent
    return base.joinpath(*parts)


def app_data_dir() -> Path:
    """Writable per-user application directory."""
    override = os.environ.get("NEXORA_DATA_DIR")
    if override:
        base = Path(override).expanduser()
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / APP_ID
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / APP_ID
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / APP_ID
    base.mkdir(parents=True, exist_ok=True)
    return base


def logs_dir() -> Path:
    d = app_data_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def screenshots_dir() -> Path:
    d = app_data_dir() / "screenshots"
    d.mkdir(parents=True, exist_ok=True)
    return d


def database_path() -> Path:
    return app_data_dir() / "nexora.db"


def bundled_browsers_dir() -> Path | None:
    """Chromium bundled next to the executable by the Windows build, if present."""
    candidate = resource_path("ms-playwright")
    return candidate if candidate.is_dir() else None



def config_path() -> Path:
    return app_data_dir() / "settings.json"
