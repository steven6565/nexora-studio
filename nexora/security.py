"""Credential handling and log redaction.

Passwords are never written to SQLite or to log files. They live in the operating
system keyring when available; otherwise they stay in memory for the session only.
"""

from __future__ import annotations

import re
from typing import Optional

SERVICE_NAME = "NexoraStudio"

_URL_WITH_AUTH = re.compile(r"(?P<scheme>[a-zA-Z][a-zA-Z0-9+.-]*://)(?P<user>[^:/@\s]+):(?P<pw>[^@/\s]+)@")
_NST = re.compile(r"(nst://[^:/\s]+:)(?P<pw>[^@\s]+)@", re.IGNORECASE)


def redact_url_credentials(text: str) -> str:
    """Replace `scheme://user:password@host` with `scheme://user:***@host`."""
    if not text:
        return text
    text = _URL_WITH_AUTH.sub(lambda m: f"{m.group('scheme')}{m.group('user')}:***@", text)
    return _NST.sub(lambda m: f"{m.group(1)}***@", text)


def mask_secret(value: Optional[str]) -> str:
    if not value:
        return ""
    if len(value) <= 2:
        return "*" * len(value)
    return value[0] + "*" * (len(value) - 2) + value[-1]


class CredentialStore:
    """Small wrapper around `keyring` with an in-memory fallback.

    The fallback is intentionally not persisted: if the platform has no secure
    keyring, credentials simply do not survive a restart instead of being written
    to disk in plain text.
    """

    def __init__(self) -> None:
        self._memory: dict[str, str] = {}
        self._keyring = None
        try:  # pragma: no cover - depends on host environment
            import keyring  # type: ignore

            backend = keyring.get_keyring()
            name = type(backend).__name__.lower()
            if "fail" not in name and "null" not in name:
                self._keyring = keyring
        except Exception:
            self._keyring = None

    @property
    def persistent(self) -> bool:
        return self._keyring is not None

    def set_password(self, ref: str, password: str) -> None:
        ref = str(ref)
        if self._keyring is not None:
            try:
                self._keyring.set_password(SERVICE_NAME, ref, password)
                return
            except Exception:
                self._keyring = None
        self._memory[ref] = password

    def get_password(self, ref: str) -> Optional[str]:
        ref = str(ref)
        if self._keyring is not None:
            try:
                value = self._keyring.get_password(SERVICE_NAME, ref)
                if value is not None:
                    return value
            except Exception:
                pass
        return self._memory.get(ref)

    def delete_password(self, ref: str) -> None:
        ref = str(ref)
        self._memory.pop(ref, None)
        if self._keyring is not None:
            try:
                self._keyring.delete_password(SERVICE_NAME, ref)
            except Exception:
                pass

    def ref_for(self, proxy_key: tuple) -> str:
        proto, host, port, user = proxy_key
        return f"proxy:{proto}://{user}@{host}:{port}"
