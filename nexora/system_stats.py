"""CPU / RAM sampling without blocking the UI thread."""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass

try:  # psutil is the preferred backend on Windows
    import psutil  # type: ignore
except Exception:  # pragma: no cover - terminal environments without psutil
    psutil = None


@dataclass
class SystemSample:
    cpu_percent: float = 0.0
    ram_used_mb: float = 0.0
    ram_total_mb: float = 0.0
    ram_percent: float = 0.0
    app_ram_mb: float = 0.0

    @property
    def available(self) -> bool:
        return self.ram_total_mb > 0


class SystemSampler:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last_cpu = SystemSample()
        self._prev_cpu: tuple[int, int] | None = None
        if psutil is not None:
            try:
                psutil.cpu_percent(interval=None)
                self._proc = psutil.Process(os.getpid())
            except Exception:
                self._proc = None
        else:
            self._proc = None
        self._total_mb = self._detect_total_mb()

    def _detect_total_mb(self) -> float:
        if psutil is not None:
            try:
                return psutil.virtual_memory().total / (1024 * 1024)
            except Exception:
                pass
        try:
            with open("/proc/meminfo", "r", encoding="utf-8") as fh:
                for line in fh:
                    if line.startswith("MemTotal:"):
                        return int(line.split()[1]) / 1024
        except OSError:
            pass
        return 0.0

    def sample(self) -> SystemSample:
        with self._lock:
            if psutil is not None:
                try:
                    vm = psutil.virtual_memory()
                    app = 0.0
                    if self._proc is not None:
                        app = self._proc.memory_info().rss / (1024 * 1024)
                    self._last_cpu = SystemSample(
                        cpu_percent=float(psutil.cpu_percent(interval=None)),
                        ram_used_mb=(vm.total - vm.available) / (1024 * 1024),
                        ram_total_mb=vm.total / (1024 * 1024),
                        ram_percent=float(vm.percent),
                        app_ram_mb=app,
                    )
                    return self._last_cpu
                except Exception:
                    pass
            return self._sample_proc()

    def _sample_proc(self) -> SystemSample:
        cpu = 0.0
        ram_used = 0.0
        try:
            with open("/proc/stat", "r", encoding="utf-8") as fh:
                values = [int(v) for v in fh.readline().split()[1:]]
            idle = values[3] + (values[4] if len(values) > 4 else 0)
            total = sum(values)
            if self._prev_cpu:
                prev_idle, prev_total = self._prev_cpu
                total_delta = total - prev_total
                idle_delta = idle - prev_idle
                if total_delta > 0:
                    cpu = max(0.0, min(100.0, 100.0 * (total_delta - idle_delta) / total_delta))
            self._prev_cpu = (idle, total)
        except (OSError, ValueError, IndexError):
            pass
        try:
            with open("/proc/meminfo", "r", encoding="utf-8") as fh:
                info = {}
                for line in fh:
                    key, _, rest = line.partition(":")
                    info[key] = int(rest.split()[0])
            total_kb = info.get("MemTotal", 0)
            avail_kb = info.get("MemAvailable", info.get("MemFree", 0))
            ram_used = (total_kb - avail_kb) / 1024
            self._total_mb = total_kb / 1024
        except (OSError, ValueError):
            pass
        app_mb = 0.0
        try:
            with open("/proc/self/status", "r", encoding="utf-8") as fh:
                for line in fh:
                    if line.startswith("VmRSS:"):
                        app_mb = int(line.split()[1]) / 1024
                        break
        except OSError:
            pass
        total = self._total_mb
        self._last_cpu = SystemSample(
            cpu_percent=round(cpu, 1),
            ram_used_mb=round(ram_used, 1),
            ram_total_mb=round(total, 1),
            ram_percent=round((ram_used / total * 100) if total else 0.0, 1),
            app_ram_mb=round(app_mb, 1),
        )
        return self._last_cpu
