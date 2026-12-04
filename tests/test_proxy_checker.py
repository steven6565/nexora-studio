from __future__ import annotations

import asyncio

import pytest

from nexora.models import ProxyCheckResult
from nexora.proxy_checker import check_batch, check_endpoint, _extract_ip
from nexora.proxy_parser import parse_line


@pytest.mark.asyncio
async def test_connection_refused_is_reported_not_raised():
    endpoint = parse_line("http://alice:topsecret@127.0.0.1:9")
    result = await check_endpoint(
        endpoint, password="topsecret", timeout=1.0,
        check_url="http://127.0.0.1:9", geo_enabled=False,
    )
    assert result.ok is False
    assert result.error
    assert "topsecret" not in result.error
    assert result.checked_at


@pytest.mark.asyncio
async def test_socks_failure_is_reported():
    endpoint = parse_line("socks5://127.0.0.1:9")
    result = await check_endpoint(
        endpoint, timeout=1.0, check_url="http://127.0.0.1:9", geo_enabled=False)
    assert result.ok is False
    assert result.error


@pytest.mark.asyncio
async def test_batch_reports_progress_and_results():
    endpoint = parse_line("http://127.0.0.1:9")
    seen = []
    results = await check_batch(
        [(1, endpoint, None), (2, endpoint, None)],
        timeout=1.0, concurrency=2, check_url="http://127.0.0.1:9",
        geo_enabled=False, progress=seen.append,
    )
    assert len(results) == 2
    assert len(seen) == 2
    assert seen[-1].done == 2 and seen[-1].total == 2
    assert all(isinstance(result, ProxyCheckResult) for _, result in results)


@pytest.mark.asyncio
async def test_batch_stop_event_short_circuits():
    endpoint = parse_line("http://127.0.0.1:9")
    stop = asyncio.Event()
    stop.set()
    results = await check_batch(
        [(1, endpoint, None)], timeout=1.0, concurrency=1,
        check_url="http://127.0.0.1:9", geo_enabled=False, stop_event=stop,
    )
    assert results == []


def test_extract_ip_variants():
    assert _extract_ip('{"ip": "203.0.113.7"}') == "203.0.113.7"
    assert _extract_ip("198.51.100.4") == "198.51.100.4"
