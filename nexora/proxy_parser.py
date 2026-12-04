"""Proxy import engine.

Accepts the formats commonly found in proxy lists and JSON exports:

    host:port
    scheme://host:port
    scheme://user:password@host:port
    user:password@host:port
    host:port@user:password
    host:port:user:password
    nst://host:port?auth=user:password&proto=socks5     (NST Gateway)

Detection is per line, so a single file may mix formats. Blank lines and
comments (`#`, `;`, `//`) are ignored. Duplicates are removed within the import.
"""

from __future__ import annotations

import ipaddress
import json
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from .models import ProxyEndpoint, ProxyProtocol

_SCHEME_RE = re.compile(r"^(?P<scheme>[a-zA-Z][a-zA-Z0-9+.-]*)://(?P<rest>.*)$")
_HOSTNAME_RE = re.compile(r"^(?=.{1,253}$)(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*$")
_SCHEME_ALIASES = {
    "http": ProxyProtocol.HTTP,
    "https": ProxyProtocol.HTTPS,
    "socks": ProxyProtocol.SOCKS5,
    "socks4": ProxyProtocol.SOCKS4,
    "socks4a": ProxyProtocol.SOCKS4,
    "socks5": ProxyProtocol.SOCKS5,
    "socks5h": ProxyProtocol.SOCKS5,
}
_NST = "nst"


@dataclass
class ParseReport:
    proxies: list[ProxyEndpoint] = field(default_factory=list)
    errors: list[tuple[str, str]] = field(default_factory=list)
    duplicates: int = 0
    _seen: set[tuple] = field(default_factory=set, repr=False)

    def add(self, endpoint: ProxyEndpoint) -> bool:
        if endpoint.key in self._seen:
            self.duplicates += 1
            return False
        self._seen.add(endpoint.key)
        self.proxies.append(endpoint)
        return True

    def error(self, raw: str, reason: str) -> None:
        self.errors.append((raw, reason))

    @property
    def total(self) -> int:
        return len(self.proxies) + len(self.errors)


def _is_valid_host(host: str) -> bool:
    host = host.strip()
    if not host:
        return False
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    if len(host) > 253:
        return False
    return bool(_HOSTNAME_RE.match(host))


def _clean_host(host: str) -> str:
    host = host.strip()
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    return host


def _split_host_port(value: str) -> tuple[str, str] | None:
    """Split `host:port`, honouring bracketed IPv6 literals."""
    value = value.strip()
    if not value:
        return None
    if value.startswith("["):
        end = value.find("]")
        if end == -1:
            return None
        host = value[1:end]
        rest = value[end + 1 :]
        if not rest.startswith(":"):
            return None
        return host, rest[1:]
    if value.count(":") == 1:
        host, port = value.rsplit(":", 1)
        return host, port
    # Bare IPv6 without a port is not a usable proxy endpoint.
    return None


def _looks_like_host_port(value: str) -> bool:
    parts = _split_host_port(value)
    return bool(parts and parts[1].isdigit() and _is_valid_host(parts[0]))


def _parse_userinfo(value: str) -> tuple[str | None, str | None]:
    if ":" in value:
        user, password = value.split(":", 1)
        return (user or None), password
    return (value or None), None


def _protocol_from_scheme(scheme: str) -> ProxyProtocol | None:
    return _SCHEME_ALIASES.get(scheme.lower())


def _make_endpoint(host: str, port: str, protocol: ProxyProtocol,
                   username: str | None, password: str | None) -> ProxyEndpoint:
    host = _clean_host(host)
    if not _is_valid_host(host):
        raise ValueError(f"invalid host: {host!r}")
    try:
        port_num = int(port)
    except (TypeError, ValueError):
        raise ValueError(f"invalid port: {port!r}") from None
    if not 0 < port_num < 65536:
        raise ValueError(f"port out of range: {port_num}")
    return ProxyEndpoint(host=host, port=port_num, protocol=protocol,
                         username=username or None, password=password)


def _parse_query(query: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for pair in query.split("&"):
        if not pair:
            continue
        key, _, value = pair.partition("=")
        out[key.strip().lower()] = value.strip()
    return out


def _parse_csv_row(raw: str) -> ProxyEndpoint:
    fields = [field.strip().strip('"').strip("'") for field in raw.split(",")]
    fields = [field for field in fields if field != ""]

    def protocol_of(value: str) -> ProxyProtocol | None:
        try:
            return _protocol_from_scheme(value)
        except Exception:
            return None

    if len(fields) == 2:
        return _make_endpoint(fields[0], fields[1], ProxyProtocol.HTTP, None, None)
    if len(fields) == 3:
        proto = protocol_of(fields[2])
        if proto is not None:
            return _make_endpoint(fields[0], fields[1], proto, None, None)
        return _make_endpoint(fields[0], fields[1], ProxyProtocol.HTTP, fields[2], None)
    if len(fields) == 4:
        return _make_endpoint(fields[0], fields[1], ProxyProtocol.HTTP, fields[2], fields[3])
    if len(fields) == 5:
        first = protocol_of(fields[0])
        middle = protocol_of(fields[2])
        last = protocol_of(fields[4])
        if first is not None:
            return _make_endpoint(fields[1], fields[2], first, fields[3], fields[4])
        if middle is not None:
            return _make_endpoint(fields[0], fields[1], middle, fields[3], fields[4])
        if last is not None:
            return _make_endpoint(fields[0], fields[1], last, fields[2], fields[3])
    raise ValueError("unrecognised CSV proxy row")


def parse_line(line: str, default_protocol: ProxyProtocol | str = ProxyProtocol.HTTP) -> ProxyEndpoint:
    """Parse a single proxy line. Raises ValueError with a readable reason."""
    raw = line.strip().strip(",;")
    if not raw:
        raise ValueError("empty line")
    default = ProxyProtocol.coerce(default_protocol) if not isinstance(default_protocol, ProxyProtocol) else default_protocol

    if "," in raw:
        return _parse_csv_row(raw)

    scheme = None
    rest = raw
    match = _SCHEME_RE.match(raw)
    if match:
        scheme = match.group("scheme").lower()
        rest = match.group("rest")
    elif "://" in raw:
        raise ValueError("unsupported scheme")

    query: dict[str, str] = {}
    if "?" in rest:
        rest, _, raw_query = rest.partition("?")
        query = _parse_query(raw_query)

    protocol = default
    if scheme == _NST:
        # NST Gateway: transport selected with ?proto=, otherwise HTTP.
        protocol = _protocol_from_scheme(query.get("proto", "http")) or ProxyProtocol.HTTP
        if "auth" in query and "@" not in rest:
            rest = f"{query['auth']}@{rest}"
        if "user" in query and "pass" in query and "@" not in rest:
            rest = f"{query['user']}:{query['pass']}@{rest}"
    elif scheme:
        resolved = _protocol_from_scheme(scheme)
        if resolved is None:
            raise ValueError(f"unsupported scheme: {scheme}")
        protocol = resolved

    username = password = None
    host_port = rest

    if "@" in rest:
        left, right = rest.rsplit("@", 1)
        if _looks_like_host_port(left) and not _looks_like_host_port(right):
            host_port = left
            username, password = _parse_userinfo(right)
        else:
            username, password = _parse_userinfo(left)
            host_port = right

    parts = _split_host_port(host_port)
    if parts:
        host, port = parts
        if not port.isdigit():
            raise ValueError(f"invalid port: {port!r}")
        return _make_endpoint(host, port, protocol, username, password)

    # `host:port:user:password` (no scheme, no @)
    if "@" not in rest and rest.count(":") == 3:
        host, port, user, password = rest.split(":")
        return _make_endpoint(host, port, protocol, user or None, password)

    # Whitespace separated: `host port [user pass]`
    tokens = rest.split()
    if len(tokens) in (2, 4) and tokens[1].isdigit():
        if len(tokens) == 4:
            return _make_endpoint(tokens[0], tokens[1], protocol, tokens[2], tokens[3])
        return _make_endpoint(tokens[0], tokens[1], protocol, None, None)

    raise ValueError("unrecognised proxy format")


def parse_text(text: str | None, default_protocol: ProxyProtocol | str = ProxyProtocol.HTTP) -> ParseReport:
    """Parse newline separated proxy list text. None/empty input yields an empty report."""
    report = ParseReport()
    if not isinstance(text, str) or not text.strip():
        return report
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", ";", "//")):
            continue
        try:
            report.add(parse_line(stripped, default_protocol))
        except ValueError as exc:
            report.error(stripped, str(exc))
    return report


def _endpoint_from_mapping(item: dict[str, Any], default_protocol: ProxyProtocol) -> ProxyEndpoint:
    if "proxy" in item and isinstance(item["proxy"], str) and item["proxy"].strip():
        endpoint = parse_line(item["proxy"], default_protocol)
    else:
        host = item.get("host") or item.get("ip") or item.get("address") or item.get("server")
        port = item.get("port")
        if host is None or port is None:
            raise ValueError("object has no host/port")
        protocol = ProxyProtocol.coerce(
            item.get("protocol") or item.get("type") or item.get("scheme"), default_protocol
        )
        username = item.get("username") or item.get("user") or item.get("login")
        password = item.get("password") or item.get("pass") or item.get("pwd")
        return _make_endpoint(str(host), str(port), protocol, username, password)
    username = item.get("username") or item.get("user") or item.get("login")
    password = item.get("password") or item.get("pass") or item.get("pwd")
    if username:
        return ProxyEndpoint(host=endpoint.host, port=endpoint.port, protocol=endpoint.protocol,
                             username=str(username), password=password)
    return endpoint


def parse_json(text: str, default_protocol: ProxyProtocol | str = ProxyProtocol.HTTP) -> ParseReport:
    """Parse a JSON array/object containing proxy strings or objects."""
    if not isinstance(text, str) or not text.strip():
        return ParseReport()
    default = ProxyProtocol.coerce(default_protocol) if not isinstance(default_protocol, ProxyProtocol) else default_protocol
    data = json.loads(text)
    if data is None:
        raise ValueError("JSON root is null")
    if isinstance(data, dict):
        for key in ("proxies", "data", "items", "list"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            data = [data]
    if not isinstance(data, list):
        raise ValueError("JSON root must be an array or an object holding one")

    report = ParseReport()
    for index, item in enumerate(data):
        raw = json.dumps(item, ensure_ascii=False) if not isinstance(item, str) else item
        try:
            if isinstance(item, str):
                endpoint = parse_line(item, default)
            elif isinstance(item, dict):
                endpoint = _endpoint_from_mapping(item, default)
            else:
                raise ValueError("unsupported array element")
        except (ValueError, TypeError, KeyError) as exc:
            report.error(raw, str(exc))
            continue
        report.add(endpoint)
    return report


def parse_any(text: str | None, default_protocol: ProxyProtocol | str = ProxyProtocol.HTTP) -> ParseReport:
    """Auto-detect JSON versus plain text. Empty/None input is safe."""
    if not isinstance(text, str) or not text.strip():
        return ParseReport()
    stripped = text.lstrip()
    if stripped.startswith(("[", "{")):
        try:
            return parse_json(text, default_protocol)
        except (json.JSONDecodeError, ValueError):
            # Fall through: some "JSON-looking" files are really plain lists.
            pass
    return parse_text(text, default_protocol)


def dedupe(endpoints: Iterable[ProxyEndpoint]) -> tuple[list[ProxyEndpoint], int]:
    seen: set[tuple] = set()
    unique: list[ProxyEndpoint] = []
    removed = 0
    for endpoint in endpoints:
        if endpoint.key in seen:
            removed += 1
            continue
        seen.add(endpoint.key)
        unique.append(endpoint)
    return unique, removed


def export_lines(endpoints: Iterable[ProxyEndpoint], *, fmt: str = "text") -> str:
    """Serialise endpoints for export. Passwords are excluded by design."""
    if fmt == "json":
        payload = [
            {
                "protocol": e.protocol.value,
                "host": e.host,
                "port": e.port,
                "username": e.username or "",
                "has_password": e.has_auth,
            }
            for e in endpoints
        ]
        return json.dumps(payload, indent=2)
    return "\n".join(e.safe_label() for e in endpoints)
