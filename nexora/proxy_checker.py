"""Concurrent proxy diagnostics.

Each check makes one request to a small, neutral endpoint through the proxy and
measures wall-clock latency. The exit IP is then geolocated with a direct lookup.
No target website is contacted, so the checker is safe to run against any list.
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from typing import Callable, Iterable

import aiohttp
from aiohttp_socks import ProxyConnector

from . import geo
from .logging_utils import get_logger
from .models import ProxyCheckResult, ProxyEndpoint, ProxyProtocol
from .security import redact_url_credentials
from .storage import utc_now

log = get_logger("checker")

MAX_BODY = 64 * 1024


def _proxy_url(endpoint: ProxyEndpoint, password: str | None) -> str:
    from urllib.parse import quote

    host = f"[{endpoint.host}]" if ":" in endpoint.host and not endpoint.host.startswith("[") else endpoint.host
    auth = ""
    if endpoint.username:
        auth = f"{quote(endpoint.username, safe='')}:{quote(password or '', safe='')}@"
    scheme = "socks5" if endpoint.protocol is ProxyProtocol.SOCKS5 else (
        "socks4" if endpoint.protocol is ProxyProtocol.SOCKS4 else "http"
    )
    return f"{scheme}://{auth}{host}:{endpoint.port}"


def _extract_ip(text: str) -> str:
    text = text.strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            for key in ("ip", "origin", "query", "address"):
                value = data.get(key)
                if isinstance(value, str) and value.strip():
                    return value.split(",")[0].strip()
    except (json.JSONDecodeError, ValueError):
        pass
    return text.split()[0][:64] if text else ""


async def check_endpoint(
    endpoint: ProxyEndpoint,
    *,
    password: str | None = None,
    timeout: float = 8.0,
    check_url: str = "https://api.ipify.org?format=json",
    geo_enabled: bool = True,
    geo_session: aiohttp.ClientSession | None = None,
) -> ProxyCheckResult:
    started = time.perf_counter()
    proxy_url = _proxy_url(endpoint, password)
    timeout_cfg = aiohttp.ClientTimeout(total=timeout)
    ip = ""
    try:
        if endpoint.protocol.is_socks:
            connector = ProxyConnector.from_url(proxy_url, rdns=True)
            async with aiohttp.ClientSession(connector=connector, timeout=timeout_cfg) as session:
                async with session.get(check_url, headers={"Cache-Control": "no-cache"},
                                       allow_redirects=False) as resp:
                    body = await resp.content.read(MAX_BODY)
                    if resp.status >= 400:
                        raise aiohttp.ClientResponseError(
                            resp.request_info, resp.history, status=resp.status,
                            message=f"HTTP {resp.status}", headers=resp.headers,
                        )
                    ip = _extract_ip(body.decode("utf-8", "replace"))
        else:
            async with aiohttp.ClientSession(timeout=timeout_cfg) as session:
                async with session.get(check_url, proxy=proxy_url,
                                       headers={"Cache-Control": "no-cache"},
                                       allow_redirects=False) as resp:
                    body = await resp.content.read(MAX_BODY)
                    if resp.status >= 400:
                        raise aiohttp.ClientResponseError(
                            resp.request_info, resp.history, status=resp.status,
                            message=f"HTTP {resp.status}", headers=resp.headers,
                        )
                    ip = _extract_ip(body.decode("utf-8", "replace"))
        latency_ms = int((time.perf_counter() - started) * 1000)
    except asyncio.TimeoutError:
        return ProxyCheckResult(False, error=f"timeout after {timeout:g}s", checked_at=utc_now())
    except Exception as exc:  # noqa: BLE001 - every failure is a data point
        message = redact_url_credentials(f"{type(exc).__name__}: {exc}")[:300]
        return ProxyCheckResult(False, error=message, checked_at=utc_now())

    if not ip:
        return ProxyCheckResult(False, latency_ms=latency_ms,
                                error="proxy responded but exit IP was not readable",
                                checked_at=utc_now())

    geo_info = None
    if geo_enabled:
        try:
            if geo_session is not None:
                geo_info = await geo.lookup(ip, geo_session)
            else:
                async with aiohttp.ClientSession() as session:
                    geo_info = await geo.lookup(ip, session)
        except Exception:  # noqa: BLE001 - geo is best effort
            geo_info = None

    return ProxyCheckResult(True, latency_ms=latency_ms, ip=ip, geo=geo_info,
                            checked_at=utc_now())


@dataclass
class BatchProgress:
    done: int
    total: int
    result: ProxyCheckResult | None = None
    endpoint: ProxyEndpoint | None = None
    proxy_id: int | None = None


async def check_batch(
    items: Iterable[tuple[int, ProxyEndpoint, str | None]],
    *,
    timeout: float,
    concurrency: int,
    check_url: str,
    geo_enabled: bool,
    progress: Callable[[BatchProgress], None] | None = None,
    stop_event: asyncio.Event | None = None,
) -> list[tuple[int, ProxyCheckResult]]:
    """Check `(proxy_id, endpoint, password)` triples with bounded concurrency."""
    items = list(items)
    total = len(items)
    semaphore = asyncio.Semaphore(max(1, concurrency))
    done = 0
    results: list[tuple[int, ProxyCheckResult]] = []
    lock = asyncio.Lock()

    async with aiohttp.ClientSession() as geo_session:
        async def worker(proxy_id: int, endpoint: ProxyEndpoint, password: str | None) -> None:
            nonlocal done
            if stop_event is not None and stop_event.is_set():
                return
            async with semaphore:
                if stop_event is not None and stop_event.is_set():
                    return
                result = await check_endpoint(
                    endpoint, password=password, timeout=timeout,
                    check_url=check_url, geo_enabled=geo_enabled,
                    geo_session=geo_session if geo_enabled else None,
                )
            async with lock:
                done += 1
                results.append((proxy_id, result))
                if progress is not None:
                    try:
                        progress(BatchProgress(done=done, total=total, result=result,
                                               endpoint=endpoint, proxy_id=proxy_id))
                    except Exception:
                        pass

        await asyncio.gather(*(worker(pid, ep, pw) for pid, ep, pw in items))
    return results
