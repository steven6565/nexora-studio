"""Domain models shared by the UI, storage and networking layers."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class ProxyProtocol(str, Enum):
    HTTP = "http"
    HTTPS = "https"
    SOCKS4 = "socks4"
    SOCKS5 = "socks5"

    @classmethod
    def coerce(cls, value: str | None, default: "ProxyProtocol" = None) -> "ProxyProtocol":
        if value is None or str(value).strip() == "":
            return default or cls.HTTP
        text = str(value).strip().lower()
        aliases = {
            "http": cls.HTTP,
            "https": cls.HTTPS,
            "socks": cls.SOCKS5,
            "socks4": cls.SOCKS4,
            "socks4a": cls.SOCKS4,
            "socks5": cls.SOCKS5,
            "socks5h": cls.SOCKS5,
        }
        if text not in aliases:
            raise ValueError(f"unsupported proxy protocol: {value!r}")
        return aliases[text]

    @property
    def is_socks(self) -> bool:
        return self in (ProxyProtocol.SOCKS4, ProxyProtocol.SOCKS5)


@dataclass(frozen=True)
class ProxyEndpoint:
    host: str
    port: int
    protocol: ProxyProtocol = ProxyProtocol.HTTP
    username: Optional[str] = None
    password: Optional[str] = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not self.host or not str(self.host).strip():
            raise ValueError("proxy host is empty")
        if not (0 < int(self.port) < 65536):
            raise ValueError(f"proxy port out of range: {self.port}")

    @property
    def key(self) -> tuple[str, int, str, str]:
        """Identity used for de-duplication (credentials matter, passwords do not)."""
        return (self.protocol.value, self.host.lower(), int(self.port), (self.username or "").lower())

    @property
    def has_auth(self) -> bool:
        return bool(self.username)

    def url(self, *, include_credentials: bool = False) -> str:
        """Connection URL. Credentials are only included when explicitly requested."""
        host = f"[{self.host}]" if ":" in self.host and not self.host.startswith("[") else self.host
        auth = ""
        if include_credentials and self.username:
            from urllib.parse import quote

            user = quote(self.username, safe="")
            secret = quote(self.password or "", safe="")
            auth = f"{user}:{secret}@"
        return f"{self.protocol.value}://{auth}{host}:{self.port}"

    def safe_label(self) -> str:
        """Human label that never contains a password."""
        if self.username:
            return f"{self.protocol.value}://{self.username}:***@{self.host}:{self.port}"
        return f"{self.protocol.value}://{self.host}:{self.port}"


@dataclass
class GeoInfo:
    ip: str = ""
    country: str = ""
    city: str = ""
    isp: str = ""


@dataclass
class ProxyCheckResult:
    ok: bool
    latency_ms: Optional[int] = None
    ip: str = ""
    geo: Optional[GeoInfo] = None
    error: str = ""
    checked_at: str = ""
