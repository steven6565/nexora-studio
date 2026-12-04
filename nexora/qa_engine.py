"""Website QA engine.

Scope, deliberately: this runs a browser against a site you have added to the
local allow-list and reports what the browser observed — HTTP status, title,
console errors, a screenshot, and optionally whether a selector is present.
It does not rotate proxies, scroll, click arbitrary elements, or interact with
ads and engagement counters. That keeps it a regression/smoke-test tool rather
than a traffic generator.
"""

from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import urlparse

from .logging_utils import get_logger

log = get_logger("qa")

_SLUG = re.compile(r"[^a-z0-9._-]+")


class QaUnavailable(RuntimeError):
    """Playwright or a Chromium build is missing."""


class NotAuthorized(PermissionError):
    """Target host is not on the local allow-list."""


@dataclass
class QaResult:
    url: str
    ok: bool = False
    status: str = "failed"          # passed | failed | blocked | error
    title: str = ""
    http_status: int | None = None
    console_errors: int = 0
    duration_ms: int = 0
    screenshot: str = ""
    error: str = ""
    detail: list[str] = field(default_factory=list)


def host_of(url: str) -> str | None:
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    return parsed.hostname.lower()


def normalize_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        raise ValueError("URL is empty")
    if "://" in url:
        if urlparse(url).scheme.lower() not in ("http", "https"):
            raise ValueError("only http(s) URLs are supported")
    elif url.lower().startswith(("javascript:", "data:", "file:", "about:")):
        raise ValueError("only http(s) URLs are supported")
    else:
        url = "https://" + url
    if host_of(url) is None:
        raise ValueError("not a valid http(s) URL")
    return url


def assert_authorized(url: str, allowed_hosts: Iterable[str]) -> str:
    host = host_of(url)
    if host is None:
        raise ValueError("not a valid http(s) URL")
    allowed = {h.strip().lower() for h in allowed_hosts if h and h.strip()}
    if host not in allowed:
        raise NotAuthorized(
            f"{host} is not approved. Add it under Settings → Approved sites "
            f"after confirming you own or are authorised to test it."
        )
    return host


def _slug(value: str) -> str:
    return _SLUG.sub("-", value.lower()).strip("-")[:60] or "site"


class QaRunner:
    """Owns one browser instance for a batch of checks."""

    def __init__(self, *, headless: bool = True, screenshot_dir: Path | None = None) -> None:
        self.headless = headless
        self.screenshot_dir = Path(screenshot_dir) if screenshot_dir else Path.cwd()
        self._pw = None
        self._browser = None

    async def __aenter__(self) -> "QaRunner":
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:  # pragma: no cover - depends on install
            raise QaUnavailable(
                "Playwright is not installed. Run: pip install playwright && playwright install chromium"
            ) from exc
        self._pw = await async_playwright().start()
        try:
            self._browser = await self._pw.chromium.launch(headless=self.headless)
        except Exception as exc:  # pragma: no cover - depends on install
            await self._pw.stop()
            self._pw = None
            raise QaUnavailable(
                f"Chromium could not start ({exc}). Run: playwright install chromium"
            ) from exc
        return self

    async def __aexit__(self, *exc_info) -> None:
        if self._browser is not None:
            try:
                await asyncio.wait_for(self._browser.close(), timeout=15)
            except Exception:
                pass
            self._browser = None
        if self._pw is not None:
            try:
                await self._pw.stop()
            except Exception:
                pass
            self._pw = None

    async def run_check(
        self,
        url: str,
        *,
        allowed_hosts: Iterable[str],
        viewport: tuple[int, int] = (1440, 900),
        timeout_ms: int = 30000,
        settle_ms: int = 1500,
        selector: str = "",
        should_stop: Callable[[], bool] | None = None,
    ) -> QaResult:
        started = time.perf_counter()
        try:
            url = normalize_url(url)
            assert_authorized(url, allowed_hosts)
        except NotAuthorized as exc:
            return QaResult(url=url, status="blocked", error=str(exc), ok=False)
        except ValueError as exc:
            return QaResult(url=url, status="error", error=str(exc), ok=False)

        if self._browser is None:
            raise QaUnavailable("browser is not running")

        host = host_of(url) or "site"
        result = QaResult(url=url)
        context = None
        try:
            context = await self._browser.new_context(
                viewport={"width": viewport[0], "height": viewport[1]},
                ignore_https_errors=False,
            )
            page = await context.new_page()
            console_errors: list[str] = []
            page.on("console", lambda msg: console_errors.append(msg.text)
                    if msg.type == "error" else None)
            page.on("pageerror", lambda err: console_errors.append(str(err)))

            response = await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            result.http_status = response.status if response else None
            if should_stop is not None and should_stop():
                result.status = "cancelled"
                result.error = "cancelled before the check finished"
                return result
            try:
                await page.wait_for_load_state("networkidle", timeout=min(8000, timeout_ms))
            except Exception:
                pass  # networkidle is best effort; long-polling pages never reach it
            if settle_ms:
                await asyncio.sleep(settle_ms / 1000)
            if should_stop is not None and should_stop():
                result.status = "cancelled"
                result.error = "cancelled before the check finished"
                return result
            result.title = (await page.title()) or ""
            result.console_errors = len(console_errors)
            result.detail = console_errors[:10]

            if selector.strip():
                try:
                    await page.wait_for_selector(selector.strip(), timeout=min(10000, timeout_ms))
                except Exception:
                    result.error = f"selector not found: {selector.strip()}"

            self.screenshot_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            shot = self.screenshot_dir / f"{stamp}-{_slug(host)}.png"
            await page.screenshot(path=str(shot), full_page=False)
            result.screenshot = str(shot)

            status_ok = result.http_status is not None and result.http_status < 400
            result.ok = bool(status_ok and not result.error)
            result.status = "passed" if result.ok else "failed"
            if result.http_status is not None and result.http_status >= 400:
                result.error = result.error or f"HTTP {result.http_status}"
        except asyncio.TimeoutError:
            result.status = "error"
            result.error = "page load timed out"
        except Exception as exc:  # noqa: BLE001 - report, do not crash the batch
            result.status = "error"
            result.error = f"{type(exc).__name__}: {exc}"[:300]
        finally:
            if context is not None:
                try:
                    await asyncio.wait_for(context.close(), timeout=10)
                except Exception:
                    pass
            result.duration_ms = int((time.perf_counter() - started) * 1000)
        return result

    async def run_many(
        self,
        urls: list[str],
        *,
        allowed_hosts: Iterable[str],
        viewport: tuple[int, int] = (1440, 900),
        timeout_ms: int = 30000,
        settle_ms: int = 1500,
        selector: str = "",
        max_parallel: int = 2,
        progress: Callable[[QaResult], None] | None = None,
    ) -> list[QaResult]:
        sem = asyncio.Semaphore(max(1, min(4, max_parallel)))
        results: list[QaResult] = []
        lock = asyncio.Lock()

        async def one(target: str) -> None:
            async with sem:
                res = await self.run_check(
                    target, allowed_hosts=allowed_hosts, viewport=viewport,
                    timeout_ms=timeout_ms, settle_ms=settle_ms, selector=selector,
                )
            async with lock:
                results.append(res)
                if progress is not None:
                    try:
                        progress(res)
                    except Exception:
                        pass

        await asyncio.gather(*(one(u) for u in urls))
        return results
