"""GitHub release updater: version comparison, integrity and optional signatures."""

from __future__ import annotations

import hashlib
import re
import shutil
import sqlite3
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import aiohttp

from .logging_utils import get_logger

log = get_logger("updater")

API = "https://api.github.com"
_VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:[-+]?(.+))?$")


@dataclass
class ReleaseAsset:
    name: str
    url: str
    size: int = 0
    digest: str = ""


@dataclass
class ReleaseInfo:
    version: str
    tag: str
    name: str
    notes: str
    published_at: str
    prerelease: bool
    html_url: str
    assets: list[ReleaseAsset] = field(default_factory=list)

    def asset(self, name: str) -> ReleaseAsset | None:
        return next((a for a in self.assets if a.name == name), None)


@dataclass
class UpdateCheck:
    current: str
    channel: str
    release: ReleaseInfo | None = None
    error: str = ""
    checked_at: str = ""

    @property
    def available(self) -> bool:
        return self.release is not None


def parse_version(text: str) -> tuple[int, int, int, int, int]:
    """Return (major, minor, patch, is_final, prerelease_number)."""
    raw = str(text or "").strip().lstrip("vV")
    match = _VERSION_RE.match(raw)
    if not match:
        return (0, 0, 0, 0, 0)
    major, minor, patch = (int(match.group(i)) for i in (1, 2, 3))
    suffix = match.group(4) or ""
    if not suffix:
        return (major, minor, patch, 1, 99999)
    if suffix.startswith("rc"):
        number = re.sub(r"\D", "", suffix) or "0"
        return (major, minor, patch, 0, int(number))
    if suffix.startswith("beta"):
        number = re.sub(r"\D", "", suffix) or "0"
        return (major, minor, patch, 0, int(number) - 1000)
    return (major, minor, patch, 0, 0)


def is_newer(candidate: str, current: str) -> bool:
    return parse_version(candidate) > parse_version(current)


def _normalize_release(payload: dict) -> ReleaseInfo | None:
    tag = str(payload.get("tag_name") or "").strip()
    if not tag or not _VERSION_RE.match(tag.lstrip("vV")):
        return None
    assets = []
    for item in payload.get("assets") or []:
        url = item.get("browser_download_url")
        if not url:
            continue
        assets.append(ReleaseAsset(
            name=str(item.get("name") or ""),
            url=str(url),
            size=int(item.get("size") or 0),
            digest=str(item.get("digest") or ""),
        ))
    return ReleaseInfo(
        version=tag.lstrip("vV"),
        tag=tag,
        name=str(payload.get("name") or tag),
        notes=str(payload.get("body") or ""),
        published_at=str(payload.get("published_at") or ""),
        prerelease=bool(payload.get("prerelease")),
        html_url=str(payload.get("html_url") or ""),
        assets=assets,
    )


async def fetch_releases(repo: str, timeout: float = 15.0,
                         session: aiohttp.ClientSession | None = None) -> list[ReleaseInfo]:
    url = f"{API}/repos/{repo}/releases?per_page=30"
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "NexoraStudio-Updater"}
    owns_session = session is None
    if session is None:
        session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout))
    try:
        async with session.get(url, headers=headers) as resp:
            if resp.status == 403:
                raise RuntimeError("GitHub rate limit reached; try again in a few minutes")
            if resp.status >= 400:
                raise RuntimeError(f"GitHub API returned HTTP {resp.status}")
            payload = await resp.json(content_type=None)
    finally:
        if owns_session:
            await session.close()
    if not isinstance(payload, list):
        raise RuntimeError("unexpected GitHub API response")
    return [release for release in (_normalize_release(item) for item in payload if isinstance(item, dict)) if release]


def select_update(releases: list[ReleaseInfo], channel: str, current: str) -> ReleaseInfo | None:
    candidates = [r for r in releases if channel == "prerelease" or not r.prerelease]
    candidates = [r for r in candidates if is_newer(r.version, current)]
    if not candidates:
        return None
    return max(candidates, key=lambda r: parse_version(r.version))


async def check_for_update(repo: str, channel: str, current: str,
                           timeout: float = 15.0) -> UpdateCheck:
    checked = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        releases = await fetch_releases(repo, timeout=timeout)
        release = select_update(releases, channel, current)
        return UpdateCheck(current=current, channel=channel, release=release, checked_at=checked)
    except Exception as exc:  # noqa: BLE001 - surfaced in the UI
        return UpdateCheck(current=current, channel=channel, error=str(exc), checked_at=checked)


def sha256_file(path: Path, chunk: int = 512 * 1024) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while True:
            block = handle.read(chunk)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


async def download_asset(
    asset: ReleaseAsset,
    destination: Path,
    *,
    progress: Callable[[int, int], None] | None = None,
    timeout: float = 600.0,
) -> Path:
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".part")
    headers = {"User-Agent": "NexoraStudio-Updater"}
    digest = hashlib.sha256()
    done = 0
    total = asset.size
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as session:
        async with session.get(asset.url, headers=headers) as resp:
            if resp.status >= 400:
                raise RuntimeError(f"download failed with HTTP {resp.status}")
            total = int(resp.headers.get("Content-Length") or asset.size or 0)
            with temporary.open("wb") as handle:
                async for block in resp.content.iter_chunked(256 * 1024):
                    handle.write(block)
                    digest.update(block)
                    done += len(block)
                    if progress is not None:
                        try:
                            progress(done, total)
                        except Exception:
                            pass
    actual = digest.hexdigest()
    expected = asset.digest.lower().removeprefix("sha256:") if asset.digest else ""
    if expected and actual != expected:
        temporary.unlink(missing_ok=True)
        raise RuntimeError("SHA-256 mismatch — download rejected")
    temporary.replace(destination)
    return destination


def verify_signature(file_path: Path, signature: bytes, public_key_hex: str) -> bool:
    """Verify a detached Ed25519 signature. Raises RuntimeError if unsupported."""
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError as exc:  # pragma: no cover - depends on install
        raise RuntimeError("cryptography is not installed; signature check unavailable") from exc
    try:
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key_hex))
        key.verify(signature, Path(file_path).read_bytes())
        return True
    except Exception:
        return False


def installer_asset(release: ReleaseInfo) -> ReleaseAsset | None:
    return release.asset("NexoraStudio-Setup.exe") or release.asset("NexoraStudio-Portable.zip")


def backup_user_data(data_dir: Path, backup_root: Path) -> Path:
    """Copy the live database safely (SQLite backup API) and settings.json."""
    data_dir = Path(data_dir)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = Path(backup_root) / f"pre-update-{stamp}"
    target.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "nexora.db"
    if db_path.exists():
        source = sqlite3.connect(str(db_path))
        dest = sqlite3.connect(str(target / "nexora.db"))
        try:
            source.backup(dest)
        finally:
            dest.close()
            source.close()
    settings = data_dir / "settings.json"
    if settings.exists():
        shutil.copy2(settings, target / "settings.json")
    return target


def launch_installer(path: Path) -> subprocess.Popen:
    if sys.platform != "win32":
        raise RuntimeError("automatic installation is only supported on Windows")
    return subprocess.Popen(
        [str(path), "/SILENT", "/CLOSEAPPLICATIONS", "/NORESTART"],
        close_fds=True,
    )


def open_release_page(url: str) -> None:
    import webbrowser

    if url:
        webbrowser.open(url)
