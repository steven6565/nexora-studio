"""URL diagnostics: DNS, TLS, redirects, HTTP status and security challenges.

The engine explains failures instead of working around them. Cloudflare
challenges and 403 blocks are reported as such and never bypassed.
"""

from __future__ import annotations

import asyncio
import socket
import ssl
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse

import aiohttp

from .qa_engine import host_of, normalize_url

MAX_REDIRECTS = 8
MAX_BODY = 256 * 1024

CATEGORY_LABELS = {
    "ok": "Reachable",
    "invalid_url": "Invalid URL",
    "unauthorized": "Not approved",
    "dns": "DNS failure",
    "tls": "TLS failure",
    "timeout": "Timeout",
    "connection": "Connection error",
    "redirect": "Redirect problem",
    "security_block": "Website security block",
    "rate_limited": "Rate limited",
    "http_error": "HTTP error",
    "application": "Application error",
}


@dataclass
class Diagnosis:
    url: str
    ok: bool = False
    final_url: str = ""
    status: int | None = None
    category: str = ""
    message: str = ""
    detail: str = ""
    dns_ok: bool = False
    tls_ok: bool = False
    redirects: list[str] = field(default_factory=list)
    blocked: bool = False

    @property
    def label(self) -> str:
        return CATEGORY_LABELS.get(self.category, self.category)


def _is_cloudflare(headers: dict, body: str) -> bool:
    server = str(headers.get("server", "")).lower()
    mitigated = str(headers.get("cf-mitigated", "")).lower()
    if mitigated == "challenge":
        return True
    markers = ("just a moment", "_cf_chl_opt", "cf-browser-verification",
               "attention required! | cloudflare", "checking your browser")
    text = body[:MAX_BODY].lower()
    return (server == "cloudflare" or "cf-ray" in headers) and any(m in text for m in markers)


def _dns_failure_text(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"


async def diagnose(url: str, allowed_hosts: list[str] | None = None,
                    timeout: float = 15.0) -> Diagnosis:
    result = Diagnosis(url=url)
    try:
        result.url = normalize_url(url)
    except ValueError as exc:
        result.category = "invalid_url"
        result.message = str(exc)
        result.detail = "Use a full http:// or https:// URL with a hostname."
        return result

    host = host_of(result.url) or ""
    restrict = allowed_hosts is not None
    allowed = {h.lower() for h in (allowed_hosts or []) if h}
    if restrict and host not in allowed:
        result.category = "unauthorized"
        result.blocked = True
        result.message = f"{host} is not on the approved list"
        result.detail = "Approve the host in Settings before diagnosing or loading it."
        return result

    parsed = urlparse(result.url)
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        await asyncio.wait_for(
            asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM),
            timeout=min(timeout, 8),
        )
        result.dns_ok = True
    except (socket.gaierror, asyncio.TimeoutError, OSError) as exc:
        result.category = "dns"
        result.message = f"Could not resolve {host}"
        result.detail = _dns_failure_text(exc) + "\nCheck the domain spelling and your network/DNS."
        return result

    current = result.url
    seen: set[str] = set()
    headers: dict = {}
    body = ""
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as session:
            for _ in range(MAX_REDIRECTS + 1):
                if current in seen:
                    result.category = "redirect"
                    result.message = "Redirect loop detected"
                    result.detail = " > ".join(result.redirects + [current])
                    return result
                seen.add(current)
                async with session.get(current, allow_redirects=False,
                                       headers={"User-Agent": "NexoraStudio-Diagnostics"}) as resp:
                    result.status = resp.status
                    headers = {k.lower(): v for k, v in resp.headers.items()}
                    location = resp.headers.get("Location")
                    raw = await resp.content.read(MAX_BODY)
                    body = raw.decode("utf-8", "replace")
                    result.final_url = str(resp.url)
                    if result.status in (301, 302, 303, 307, 308) and location:
                        nxt = urljoin(current, location)
                        next_host = host_of(nxt)
                        if next_host is None:
                            result.category = "redirect"
                            result.message = "Redirect target is not a valid http(s) URL"
                            result.detail = nxt
                            return result
                        if restrict and next_host not in allowed:
                            result.category = "unauthorized"
                            result.blocked = True
                            result.message = f"Redirect leaves the approved list ({next_host})"
                            result.detail = "The site redirected to a host you have not approved. The request was stopped."
                            result.redirects.append(nxt)
                            return result
                        result.redirects.append(nxt)
                        current = nxt
                        continue
                    break
            else:
                result.category = "redirect"
                result.message = "Too many redirects"
                result.detail = " > ".join(result.redirects)
                return result
        result.tls_ok = result.url.startswith("https://")
    except aiohttp.ClientConnectorCertificateError as exc:
        result.category = "tls"
        result.message = "TLS certificate rejected"
        result.detail = f"{exc}\nThe certificate is expired, mismatched or not trusted."
        return result
    except ssl.SSLError as exc:
        result.category = "tls"
        result.message = "TLS handshake failed"
        result.detail = str(exc)
        return result
    except asyncio.TimeoutError:
        result.category = "timeout"
        result.message = f"No response within {timeout:g}s"
        result.detail = "The host may be slow, overloaded or blocking this network."
        return result
    except aiohttp.ClientError as exc:
        result.category = "connection"
        result.message = "Could not connect"
        result.detail = f"{type(exc).__name__}: {exc}"
        return result
    except Exception as exc:  # noqa: BLE001
        result.category = "connection"
        result.message = "Unexpected network error"
        result.detail = f"{type(exc).__name__}: {exc}"
        return result

    if _is_cloudflare(headers, body):
        result.category = "security_block"
        result.blocked = True
        result.message = "Cloudflare challenge detected"
        result.detail = ("The site is presenting a browser challenge. Nexora does not solve or "
                         "bypass challenges. Test the staging environment or ask the site owner "
                         "to allow your test runner.")
        return result

    if result.status == 403:
        result.category = "security_block"
        result.blocked = True
        result.message = "HTTP 403 — access denied by the website"
        result.detail = ("The server refused this client. This is a website security restriction, "
                         "not a Nexora bug. Check allow-listed IPs, bot rules or use a test host.")
        return result
    if result.status == 429:
        result.category = "rate_limited"
        result.blocked = True
        result.message = "HTTP 429 — too many requests"
        result.detail = "Wait before retrying; repeated retries will extend the block."
        return result
    if result.status is not None and result.status >= 500:
        result.category = "application"
        result.message = f"HTTP {result.status} — server/application error"
        result.detail = "The website itself is failing. Retry later or check the server logs."
        return result
    if result.status is not None and result.status >= 400:
        result.category = "http_error"
        result.message = f"HTTP {result.status}"
        result.detail = "The page returned an error status."
        return result

    result.ok = True
    result.category = "ok"
    if result.redirects:
        result.message = f"Reachable after {len(result.redirects)} redirect(s)"
    else:
        result.message = "Reachable"
    return result
