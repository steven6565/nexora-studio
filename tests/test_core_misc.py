from __future__ import annotations

import json

from nexora.config import Settings, SettingsManager
from nexora.proxy_checker import _extract_ip
from nexora.system_stats import SystemSampler


def test_settings_clamping():
    s = Settings(proxy_concurrency=0, proxy_timeout_s=-5, theme="nonsense",
                 qa_viewport_width=10, check_url="ftp://x").sanitized()
    assert s.proxy_concurrency == 1
    assert s.proxy_timeout_s == 1.0
    assert s.theme == "dark"
    assert s.qa_viewport_width == 320
    assert s.check_url.startswith("https://")


def test_settings_roundtrip(tmp_path):
    path = tmp_path / "settings.json"
    mgr = SettingsManager(path)
    mgr.load()
    mgr.settings.proxy_timeout_s = 12.5
    mgr.settings.theme = "light"
    mgr.save()

    mgr2 = SettingsManager(path)
    loaded = mgr2.load()
    assert loaded.proxy_timeout_s == 12.5
    assert loaded.theme == "light"
    assert json.loads(path.read_text())["theme"] == "light"


def test_settings_corrupt_file_falls_back(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{not json")
    assert SettingsManager(path).load().theme == "dark"


def test_extract_ip():
    assert _extract_ip('{"ip":"1.2.3.4"}') == "1.2.3.4"
    assert _extract_ip('{"origin":"5.6.7.8, 9.9.9.9"}') == "5.6.7.8"
    assert _extract_ip("8.8.8.8\n") == "8.8.8.8"
    assert _extract_ip("") == ""


def test_system_sampler_returns_numbers():
    sample = SystemSampler().sample()
    assert isinstance(sample.cpu_percent, float)
    assert sample.cpu_percent >= 0
    assert sample.ram_used_mb >= 0
