"""Shared application services passed to every page."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from .config import Settings, SettingsManager
from .security import CredentialStore
from .sessions import SessionManager
from .storage import Database
from .system_stats import SystemSampler
from .worker import TaskManager


@dataclass
class AppContext:
    db: Database
    settings_manager: SettingsManager
    credentials: CredentialStore
    sampler: SystemSampler
    tasks: TaskManager
    sessions: SessionManager = field(default_factory=SessionManager)
    app_started_at: float = field(default_factory=time.monotonic)

    @property
    def settings(self) -> Settings:
        return self.settings_manager.settings
