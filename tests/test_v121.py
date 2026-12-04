"""v1.2.1 regressions: authenticated imports and NULL-safe proxy rows."""

from __future__ import annotations

import sqlite3

import pytest

from nexora.models import ProxyProtocol
from nexora.proxy_parser import export_lines, parse_any, parse_text
from nexora.security import CredentialStore
from nexora.storage import Database


@pytest.mark.parametrize("line,protocol", [
    ("http://alice:s3cret@203.0.113.10:8080", ProxyProtocol.HTTP),
    ("https://alice:s3cret@203.0.113.10:8443", ProxyProtocol.HTTPS),
    ("socks4://alice:s3cret@203.0.113.10:1080", ProxyProtocol.SOCKS4),
    ("socks5://alice:s3cret@203.0.113.10:1080", ProxyProtocol.SOCKS5),
    ("socks5h://alice:s3cret@203.0.113.10:1080", ProxyProtocol.SOCKS5),
    ("nst://gateway.example.com:8443?auth=alice:s3cret&proto=socks5", ProxyProtocol.SOCKS5),
    ("nst://gateway.example.com:8443?auth=alice:s3cret", ProxyProtocol.HTTP),
    ("alice:s3cret@203.0.113.10:3128", ProxyProtocol.HTTP),
    ("203.0.113.10:3128:alice:s3cret", ProxyProtocol.HTTP),
    ("socks5,203.0.113.10,1080,alice,s3cret", ProxyProtocol.SOCKS5),
])
def test_authenticated_formats_parse(line, protocol):
    report = parse_text(line)
    assert report.errors == []
    endpoint = report.proxies[0]
    assert endpoint.protocol is protocol
    assert endpoint.username == "alice"
    assert endpoint.password == "s3cret"
    assert endpoint.port > 0


def test_empty_and_none_inputs_are_safe():
    assert parse_any(None).proxies == []
    assert parse_any("").proxies == []
    assert parse_any("   \n\n").proxies == []
    assert parse_any("null").proxies == []
    assert parse_text(None).total == 0


def test_duplicate_detection_includes_identity_not_password():
    report = parse_text(
        "http://alice:one@203.0.113.10:8080\n"
        "http://alice:two@203.0.113.10:8080\n"
        "http://bob:one@203.0.113.10:8080\n"
    )
    assert len(report.proxies) == 2
    assert report.duplicates == 1
    assert {p.username for p in report.proxies} == {"alice", "bob"}


def test_authenticated_insert_dedupe_and_redaction(tmp_path):
    db = Database(tmp_path / "proxies.db")
    store = CredentialStore()
    try:
        first = parse_text("socks5://alice:s3cret@203.0.113.10:1080").proxies
        added, dup = db.add_proxies(first, source="manual", credential_store=store)
        assert (added, dup) == (1, 0)
        again, dup = db.add_proxies(first, source="manual", credential_store=store)
        assert (again, dup) == (0, 1)

        row = db.list_proxies()[0]
        assert row.has_password is True
        assert row.username == "alice"
        assert row.protocol == "socks5"
        assert store.get_password(row.credential_ref) == "s3cret"
        assert b"s3cret" not in (tmp_path / "proxies.db").read_bytes()
        assert "s3cret" not in export_lines([row.endpoint])
        assert db.counts().total == 1
    finally:
        db.close()


def _legacy_db(path):
    """A pre-1.0 style database where text columns were nullable."""
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE proxies (
            id INTEGER PRIMARY KEY AUTOINCREMENT, protocol TEXT, host TEXT, port INTEGER,
            username TEXT, has_password INTEGER, credential_ref TEXT, source TEXT,
            created_at TEXT);
        CREATE TABLE proxy_checks (
            id INTEGER PRIMARY KEY AUTOINCREMENT, proxy_id INTEGER, checked_at TEXT,
            ok INTEGER, latency_ms INTEGER, ip TEXT, country TEXT, city TEXT, isp TEXT,
            error TEXT);
    """)
    conn.execute("INSERT INTO proxies(protocol, host, port, username, has_password,"
                 " source, created_at) VALUES('http','1.1.1.1',8080,NULL,0,NULL,'t')")
    conn.execute("INSERT INTO proxy_checks(proxy_id, checked_at, ok, latency_ms, ip,"
                 " country, city, isp, error) VALUES(1,'t',1,NULL,NULL,NULL,NULL,NULL,NULL)")
    conn.commit()
    conn.close()
    return Database(path)


def test_legacy_null_columns_do_not_crash_refresh(tmp_path):
    db = _legacy_db(tmp_path / "legacy.db")
    try:
        row = db.list_proxies()[0]
        assert row.source == "" and row.username == ""
        assert row.isp == "" and row.city == "" and row.country == ""
        assert row.latency_ms is None and row.check_ok == 1
        assert len(row.isp) == 0
        assert row.status == "active"
        # this is the refresh() path that crashed with len(None)
        assert db.list_proxies(search="")[0].id == row.id
    finally:
        db.close()
