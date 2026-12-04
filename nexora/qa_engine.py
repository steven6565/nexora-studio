"""Website QA engine.

Scope, deliberately: browser checks run only against hosts on the local
allow-list. The workflow executor supports navigation, waiting, assertions,
screenshots and metadata extraction. It does not click, scroll, refresh in a
loop, rotate proxies, open many tabs, or interact with ads. That keeps it a
regression tool rather than a traffic generator.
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

BLOCKED_403 = (
    "HTTP 403 — the website refused this client. This is the site's security "
    "policy, not a Nexora failure. Use a staging host or ask the site owner to "
    "allow your test runner. Nexora will not bypass it."
)
BLOCKED_CHALLENGE = (
    "The website presented a Cloudflare/bot challenge. Automated access is "
    "blocked and will not be bypassed. Test a staging environment instead."
)
BLOCKED_REDIRECT = (
    "The page redirected to {host}, which is not on the approved list. "
    "The request was stopped."
)


class QaUnavailable(RuntimeError):
    """Playwright or a Chromium build is missing."""


class NotAuthorized(PermissionError):
    """Target host is not on the local allow-list."""


@dataclass
class QaResult:
    url: str
    ok: bool = False
    status: str = "failed"          # passed | failed | blocked | error | cancelled
    title: str = ""
    http_status: int | None = None
    console_errors: int = 0
    duration_ms: int = 0
    screenshot: str = ""
    error: str = ""
    detail: list[str] = field(default_factory=list)
    blocked: bool = False
    final_url: str = ""
    extracted: dict = field(default_factory=dict)
    step_log: list[str] = field(default_factory=list)
    screenshots: list[str] = field(default_factory=list)


def host_of(url: str) -> str | None:
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    host = parsed.hostname.lower()
    if any(ch.isspace() for ch in host) or "/" in host or "\\" in host:
        return None
    return host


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

    # ----------------------------------------------------------------- helpers
    async def _capture(self, page, host: str, suffix: str = "") -> str:
        self.screenshot_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]
        tail = f"-{suffix}" if suffix else ""
        target = self.screenshot_dir / f"{stamp}-{_slug(host)}{tail}.png"
        try:
            await page.screenshot(path=str(target), full_page=False)
            return str(target)
        except Exception:
            return ""

    async def _blocked_reason(self, page, response, allowed: set[str]) -> str:
        final = page.url
        host = host_of(final)
        if host and allowed and host not in allowed:
            return BLOCKED_REDIRECT.format(host=host)
        status = response.status if response is not None else None
        if status == 403:
            try:
                headers = {k.lower(): v for k, v in (response.headers or {}).items()}
                content = (await page.content())[:200_000].lower()
            except Exception:
                headers, content = {}, ""
            challenge = (headers.get("cf-mitigated") == "challenge" or
                         "cf_chl_opt" in content or "just a moment" in content or
                         "_cf_chl" in content or "attention required! | cloudflare" in content)
            return BLOCKED_CHALLENGE if challenge else BLOCKED_403
        if status == 429:
            return ("HTTP 429 — the site is rate limiting this client. Wait before retrying; "
                    "Nexora will not attempt to evade the limit.")
        return ""

    async def _wait_gate(self, should_stop: Callable[[], bool] | None,
                         paused: Callable[[], bool] | None) -> None:
        while paused is not None and paused():
            if should_stop is not None and should_stop():
                return
            await asyncio.sleep(0.2)
        if should_stop is not None and should_stop():
            return

    # ------------------------------------------------------------------- check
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
            return QaResult(url=url, status="blocked", blocked=True, error=str(exc), ok=False)
        except ValueError as exc:
            return QaResult(url=url, status="error", error=str(exc), ok=False)

        if self._browser is None:
            raise QaUnavailable("browser is not running")

        allowed = {h.strip().lower() for h in allowed_hosts if h and h.strip()}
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
            result.final_url = page.url
            blocked = await self._blocked_reason(page, response, allowed)
            if blocked:
                result.blocked = True
                result.status = "blocked"
                result.error = blocked
                result.screenshot = await self._capture(page, host, "blocked")
                return result
            if should_stop is not None and should_stop():
                result.status = "cancelled"
                result.error = "cancelled before the check finished"
                return result
            try:
                await page.wait_for_load_state("networkidle", timeout=min(8000, timeout_ms))
            except Exception:
                pass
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

            result.screenshot = await self._capture(page, host)
            if result.screenshot:
                result.screenshots.append(result.screenshot)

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

    # ---------------------------------------------------------------- workflow
    async def run_workflow(
        self,
        workflow,
        url: str,
        *,
        allowed_hosts: Iterable[str],
        viewport: tuple[int, int] = (1440, 900),
        timeout_ms: int = 30000,
        should_stop: Callable[[], bool] | None = None,
        paused: Callable[[], bool] | None = None,
        preview: Callable[[bytes], None] | None = None,
        on_step: Callable[[str], None] | None = None,
    ) -> QaResult:
        started = time.perf_counter()
        try:
            url = normalize_url(url)
            assert_authorized(url, allowed_hosts)
        except NotAuthorized as exc:
            return QaResult(url=url, status="blocked", blocked=True, error=str(exc))
        except ValueError as exc:
            return QaResult(url=url, status="error", error=str(exc))

        allowed = {h.strip().lower() for h in allowed_hosts if h and h.strip()}
        host = host_of(url) or "site"
        result = QaResult(url=url)
        context = None
        page = None
        last_preview = 0.0

        async def maybe_preview(force: bool = False) -> None:
            nonlocal last_preview
            if preview is None or page is None:
                return
            now = time.monotonic()
            if not force and now - last_preview < 1.2:
                return
            last_preview = now
            try:
                data = await page.screenshot(type="png")
                preview(data)
            except Exception:
                pass

        try:
            context = await self._browser.new_context(
                viewport={"width": viewport[0], "height": viewport[1]},
                ignore_https_errors=False,
            )
            page = await context.new_page()
            errors: list[str] = []
            page.on("console", lambda msg: errors.append(msg.text)
                    if msg.type == "error" else None)
            page.on("pageerror", lambda err: errors.append(str(err)))

            response = await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            result.http_status = response.status if response else None
            result.final_url = page.url
            reason = await self._blocked_reason(page, response, allowed)
            if reason:
                result.status = "blocked"
                result.blocked = True
                result.error = reason
                result.screenshot = await self._capture(page, host, "blocked")
                return result
            await maybe_preview(force=True)

            for index, step in enumerate(workflow.steps, 1):
                if should_stop is not None and should_stop():
                    result.status = "cancelled"
                    result.error = "stopped by user"
                    break
                await self._wait_gate(should_stop, paused)
                if should_stop is not None and should_stop():
                    result.status = "cancelled"
                    result.error = "stopped by user"
                    break
                kind = step.kind
                label = f"{index}. {kind}"
                if kind == "open":
                    target = normalize_url(step.value) if step.value.strip() else url
                    assert_authorized(target, allowed)
                    response = await page.goto(target, wait_until="domcontentloaded",
                                               timeout=step.timeout_ms or timeout_ms)
                    result.http_status = response.status if response else None
                    result.final_url = page.url
                    reason = await self._blocked_reason(page, response, allowed)
                    if reason:
                        result.status = "blocked"
                        result.blocked = True
                        result.error = reason
                        break
                elif kind == "wait":
                    ms = int(step.value or step.timeout_ms or 0)
                    remaining = max(0, min(ms, 30000)) / 1000
                    while remaining > 0:
                        if should_stop is not None and should_stop():
                            break
                        chunk = min(0.1, remaining)
                        await asyncio.sleep(chunk)
                        remaining -= chunk
                        await self._wait_gate(should_stop, paused)
                elif kind == "assert_selector":
                    await page.wait_for_selector(step.value.strip(),
                                                 timeout=step.timeout_ms or 10000)
                elif kind == "assert_text":
                    content = (await page.content())[:2_000_000].lower()
                    if step.value.strip().lower() not in content:
                        raise AssertionError(f"text not found: {step.value.strip()[:80]}")
                elif kind == "screenshot":
                    path = await self._capture(page, host, f"step{index}")
                    if path:
                        result.screenshots.append(path)
                        result.screenshot = path
                elif kind == "extract":
                    keys = [k.strip() for k in (step.value or "").split(",") if k.strip()]
                    data = await page.evaluate(
                        """() => {
                            const meta = document.querySelector('meta[name="description"]');
                            return {
                              title: document.title || '',
                              url: location.href,
                              meta_description: meta ? (meta.content || '') : '',
                              h1: document.querySelector('h1') ? document.querySelector('h1').innerText : '',
                              text_length: document.body ? document.body.innerText.length : 0,
                              links: document.querySelectorAll('a').length
                            };
                        }"""
                    )
                    wanted = keys or list(data.keys())
                    for key in wanted:
                        if key in data:
                            result.extracted[key] = data[key]
                else:
                    raise ValueError(f"unsupported step kind: {kind}")
                result.step_log.append(f"{label}: ok")
                if on_step is not None:
                    try:
                        on_step(result.step_log[-1])
                    except Exception:
                        pass
                await maybe_preview()

            result.title = (await page.title()) or ""
            result.console_errors = len(errors)
            result.detail = errors[:10]
            result.final_url = page.url
            if result.screenshot == "" and page is not None:
                path = await self._capture(page, host, "final")
                if path:
                    result.screenshots.append(path)
                    result.screenshot = path
            if result.status not in ("blocked", "cancelled"):
                result.ok = True
                result.status = "passed"
        except asyncio.TimeoutError:
            result.status = "failed"
            result.error = "step timed out"
        except AssertionError as exc:
            result.status = "failed"
            result.error = f"assertion failed: {exc}"
        except NotAuthorized as exc:
            result.status = "blocked"
            result.blocked = True
            result.error = str(exc)
        except Exception as exc:  # noqa: BLE001
            result.status = "failed"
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
