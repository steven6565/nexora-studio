"""Aggregated, explainable health checks for the dashboard."""

from __future__ import annotations

import os
import shutil
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import aiohttp

from . import paths
from .config import Settings
from .storage import Database
from .system_stats import SystemSampler

LEVELS = ("ok", "warn", "error")


@dataclass
class HealthItem:
    name: str
    ok: bool
    detail: str
    level: str = "ok"


@dataclass
class HealthReport:
    items: list[HealthItem] = field(default_factory=list)
    started_at: str = ""
    duration_ms: int = 0

    @property
    def overall_ok(self) -> bool:
        return all(item.level != "error" for item in self.items)

    @property
    def worst(self) -> str:
        if any(i.level == "error" for i in self.items):
            return "error"
        if any(i.level == "warn" for i in self.items):
            return "warn"
        return "ok"

    def text(self) -> str:
        lines = [f"Nexora Studio health report — {self.started_at}", ""]
        for item in self.items:
            mark = {"ok": "PASS", "warn": "WARN", "error": "FAIL"}[item.level]
            lines.append(f"[{mark}] {item.name}: {item.detail}")
        lines.append("")
        lines.append(f"Overall: {'healthy' if self.overall_ok else 'attention required'} "
                     f"({self.duration_ms} ms)")
        return "\n".join(lines)


def browser_engine_status() -> tuple[bool, str]:
    try:
        from playwright._impl._driver import compute_driver_executable

        node, cli = compute_driver_executable()
        if not (Path(node).exists() and Path(cli).exists()):
            return False, "Playwright driver files are missing"
    except Exception as exc:  # noqa: BLE001
        return False, f"Playwright is not installed ({type(exc).__name__})"
    configured = os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or ""
    browsers = Path(configured) if configured else None
    if browsers is None:
        local = os.environ.get("LOCALAPPDATA")
        browsers = Path(local) / "ms-playwright" if local else Path.home() / ".cache" / "ms-playwright"
    if browsers.is_dir() and any(browsers.glob("chromium-*")):
        return True, f"Chromium found in {browsers}"
    return False, "Chromium is not installed (run --install-browser)"


async def run_health(db: Database, sampler: SystemSampler, settings: Settings,
                     app_started_at: float, check_network: bool = True) -> HealthReport:
    started = time.perf_counter()
    report = HealthReport(started_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))

    try:
        db_ok, db_detail = db.healthcheck()
        report.items.append(HealthItem("Database", db_ok, db_detail,
                                       "ok" if db_ok else "error"))
    except Exception as exc:  # noqa: BLE001
        report.items.append(HealthItem("Database", False, f"{type(exc).__name__}: {exc}", "error"))

    try:
        sample = sampler.sample()
        cpu_level = "ok" if sample.cpu_percent < 90 else "warn"
        report.items.append(HealthItem("CPU", sample.cpu_percent < 90,
                                       f"{sample.cpu_percent:.0f}% used", cpu_level))
        ram_level = "ok" if sample.ram_percent < 90 else "warn"
        report.items.append(HealthItem("Memory", sample.ram_percent < 90,
                                       f"{sample.ram_used_mb:,.0f} / {sample.ram_total_mb:,.0f} MB "
                                       f"({sample.ram_percent:.0f}%)", ram_level))
    except Exception as exc:  # noqa: BLE001
        report.items.append(HealthItem("CPU / Memory", False, str(exc), "warn"))

    try:
        usage = shutil.disk_usage(paths.app_data_dir())
        free_mb = usage.free / (1024 * 1024)
        level = "ok" if free_mb > 500 else "warn"
        report.items.append(HealthItem("Disk space", free_mb > 500, f"{free_mb:,.0f} MB free", level))
    except Exception as exc:  # noqa: BLE001
        report.items.append(HealthItem("Disk space", False, str(exc), "warn"))

    timeout = aiohttp.ClientTimeout(total=8)
    headers = {"User-Agent": "NexoraStudio-Health"}
    if check_network:
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.head("https://github.com", headers=headers,
                                        allow_redirects=True) as resp:
                    ok = resp.status < 500
                    report.items.append(HealthItem(
                        "Network", ok, f"github.com returned HTTP {resp.status}",
                        "ok" if ok else "warn"))
        except Exception as exc:  # noqa: BLE001
            report.items.append(HealthItem("Network", False, f"{type(exc).__name__}: {exc}", "error"))

        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(
                    f"https://api.github.com/repos/{settings.update_repo}/releases?per_page=1",
                    headers={**headers, "Accept": "application/vnd.github+json"},
                ) as resp:
                    ok = resp.status == 200
                    report.items.append(HealthItem(
                        "Update service", ok, f"GitHub API HTTP {resp.status} "
                        f"({'stable' if settings.update_channel == 'stable' else 'pre-release'} channel)",
                        "ok" if ok else "warn"))
        except Exception as exc:  # noqa: BLE001
            report.items.append(HealthItem("Update service", False, str(exc), "warn"))
    else:
        report.items.append(HealthItem("Network", True, "skipped (offline check)", "ok"))
        report.items.append(HealthItem("Update service", True, "skipped (offline check)", "ok"))

    try:
        browser_ok, browser_detail = browser_engine_status()
        report.items.append(HealthItem("Browser engine", browser_ok, browser_detail,
                                       "ok" if browser_ok else "warn"))
    except Exception as exc:  # noqa: BLE001
        report.items.append(HealthItem("Browser engine", False, str(exc), "warn"))

    uptime = int(time.monotonic() - app_started_at)
    report.items.append(HealthItem(
        "Application uptime", True,
        f"{uptime // 3600}h {(uptime % 3600) // 60}m {uptime % 60}s", "ok"))

    try:
        counts = db.counts()
        passed, failed = db.qa_counts()
        report.items.append(HealthItem(
            "Test data", True,
            f"{counts.total:,} proxies · {passed:,} tests passed · {failed:,} failed", "ok"))
    except Exception as exc:  # noqa: BLE001
        report.items.append(HealthItem("Test data", False, str(exc), "warn"))

    report.duration_ms = int((time.perf_counter() - started) * 1000)
    return report
