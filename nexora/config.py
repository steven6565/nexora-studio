"""Application settings, persisted as JSON next to the SQLite database."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from . import paths


@dataclass
class Settings:
    theme: str = "dark"                  # "dark" | "light" | "system"
    proxy_timeout_s: float = 8.0
    proxy_concurrency: int = 40
    check_url: str = "https://api.ipify.org?format=json"
    geo_enabled: bool = True
    qa_timeout_s: float = 30.0
    qa_wait_ms: int = 1500
    qa_viewport_width: int = 1440
    qa_viewport_height: int = 900
    qa_headless: bool = True
    qa_max_parallel: int = 2
    reduce_motion: bool = False
    open_logs_folder: str = ""
    update_channel: str = "stable"       # "stable" | "prerelease"
    auto_check_updates: bool = True
    update_repo: str = "steven6565/nexora-studio"
    update_public_key: str = ""          # optional Ed25519 public key (hex)
    workflow_preview: bool = True

    def sanitized(self) -> "Settings":
        self.theme = self.theme if self.theme in {"dark", "light", "system"} else "dark"
        self.proxy_timeout_s = _clamp_float(self.proxy_timeout_s, 1.0, 120.0, 8.0)
        self.proxy_concurrency = _clamp_int(self.proxy_concurrency, 1, 200, 40)
        self.qa_timeout_s = _clamp_float(self.qa_timeout_s, 5.0, 300.0, 30.0)
        self.qa_wait_ms = _clamp_int(self.qa_wait_ms, 0, 60000, 1500)
        self.qa_viewport_width = _clamp_int(self.qa_viewport_width, 320, 3840, 1440)
        self.qa_viewport_height = _clamp_int(self.qa_viewport_height, 240, 2160, 900)
        self.qa_max_parallel = _clamp_int(self.qa_max_parallel, 1, 4, 2)
        if not str(self.check_url).startswith(("http://", "https://")):
            self.check_url = "https://api.ipify.org?format=json"
        self.update_channel = self.update_channel if self.update_channel in {"stable", "prerelease"} else "stable"
        self.update_repo = str(self.update_repo or "steven6565/nexora-studio").strip().strip("/")
        if self.update_repo.count("/") != 1 or " " in self.update_repo:
            self.update_repo = "steven6565/nexora-studio"
        key = "".join(ch for ch in str(self.update_public_key or "") if ch in "0123456789abcdefABCDEF")
        self.update_public_key = key if len(key) == 64 else ""
        return self



def _clamp_int(value: object, low: int, high: int, fallback: int) -> int:
    try:
        return max(low, min(high, int(value)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return fallback


def _clamp_float(value: object, low: float, high: float, fallback: float) -> float:
    try:
        return max(low, min(high, float(value)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return fallback


class SettingsManager:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else paths.config_path()
        self.settings = Settings()

    def load(self) -> Settings:
        data: dict = {}
        try:
            if self.path.exists():
                data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {}
        allowed = {f.name for f in fields(Settings)}
        clean = {k: v for k, v in data.items() if k in allowed}
        self.settings = Settings(**clean).sanitized()
        return self.settings

    def save(self, settings: Settings | None = None) -> None:
        if settings is not None:
            self.settings = settings.sanitized()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self.settings), indent=2), encoding="utf-8")
        os.replace(tmp, self.path)
