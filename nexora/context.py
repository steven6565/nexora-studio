"""Shared application services passed to every page."""

from __future__ import annotations

from dataclasses import dataclass

from .config import Settings, SettingsManager
from .security import CredentialStore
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

    @property
    def settings(self) -> Settings:
        return self.settings_manager.settings
