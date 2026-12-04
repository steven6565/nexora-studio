from __future__ import annotations

import pytest

from nexora.models import GeoInfo, ProxyCheckResult
from nexora.proxy_parser import parse_line
from nexora.storage import Database, utc_now


@pytest.fixture()
def db(tmp_path):
    database = Database(tmp_path / "test.db")
    yield database
    database.close()


def test_add_and_dedupe(db):
    a = parse_line("1.1.1.1:1")
    b = parse_line("2.2.2.2:2")
    added, dup = db.add_proxies([a, b, a], source="file.txt")
    assert (added, dup) == (2, 1)
    added, dup = db.add_proxies([a], source="again")
    assert (added, dup) == (0, 1)


def test_counts_and_status(db):
    db.add_proxies([parse_line("1.1.1.1:1"), parse_line("2.2.2.2:2"), parse_line("3.3.3.3:3")])
    assert db.counts().total == 3
    assert db.counts().unchecked == 3
    rows = db.list_proxies()
    db.record_check(rows[0].id, ProxyCheckResult(True, latency_ms=120, ip="9.9.9.9",
                                                  geo=GeoInfo("9.9.9.9", "DE", "Berlin", "ISP"),
                                                  checked_at=utc_now()))
    db.record_check(rows[1].id, ProxyCheckResult(False, error="timeout", checked_at=utc_now()))
    counts = db.counts()
    assert (counts.active, counts.inactive, counts.unchecked) == (1, 1, 1)

    rows = {r.id: r for r in db.list_proxies()}
    active = next(r for r in rows.values() if r.status == "active")
    assert active.country == "DE" and active.latency_ms == 120
    inactive = next(r for r in rows.values() if r.status == "inactive")
    assert inactive.status == "inactive"

    assert len(db.list_proxies(status="active")) == 1
    assert len(db.list_proxies(search="DE")) == 1


def test_latest_check_wins(db):
    db.add_proxies([parse_line("1.1.1.1:1")])
    row = db.list_proxies()[0]
    db.record_check(row.id, ProxyCheckResult(False, error="fail"))
    db.record_check(row.id, ProxyCheckResult(True, latency_ms=50, ip="8.8.8.8"))
    assert db.list_proxies()[0].status == "active"
    assert db.average_latency() == 50.0


def test_delete_cascades_checks(db):
    db.add_proxies([parse_line("1.1.1.1:1")])
    row = db.list_proxies()[0]
    db.record_check(row.id, ProxyCheckResult(True, latency_ms=10, ip="1.1.1.1"))
    assert db.delete_proxies([row.id]) == 1
    assert db.counts().total == 0
    with db._lock:
        assert db._conn.execute("SELECT COUNT(*) FROM proxy_checks").fetchone()[0] == 0


def test_credentials_not_stored_plaintext(db, tmp_path):
    from nexora.security import CredentialStore

    store = CredentialStore()
    ep = parse_line("http://alice:supersecret@1.1.1.1:8080")
    db.add_proxies([ep], credential_store=store)
    row = db.list_proxies()[0]
    assert row.has_password is True
    assert row.credential_ref
    assert store.get_password(row.credential_ref) == "supersecret"
    raw = (tmp_path / "test.db").read_bytes()
    assert b"supersecret" not in raw


def test_qa_runs(db):
    run_id = db.start_qa_run("https://example.com")
    db.finish_qa_run(run_id, status="passed", ok=True, title="Example", http_status=200,
                     duration_ms=900, screenshot_path="/tmp/x.png")
    run_id2 = db.start_qa_run("https://example.org")
    db.finish_qa_run(run_id2, status="failed", ok=False, error="HTTP 500", http_status=500)
    runs = db.list_qa_runs()
    assert len(runs) == 2
    assert runs[0].url == "https://example.org" and runs[0].ok is False
    assert db.qa_counts() == (1, 1)


def test_allowed_sites(db):
    assert not db.is_allowed("example.com")
    db.add_allowed_site("Example.com", "demo")
    assert db.is_allowed("example.com")
    assert db.allowed_sites() == [("example.com", "demo")]
    db.add_allowed_site("example.com")
    assert len(db.allowed_sites()) == 1
    db.remove_allowed_site("example.com")
    assert not db.is_allowed("example.com")


def test_interrupted_runs_are_recovered(db):
    run_id = db.start_qa_run("https://example.com")
    assert db.recover_interrupted_runs() == 1
    run = db.list_qa_runs()[0]
    assert run.id == run_id and run.status == "error" and run.ok is False
    assert "interrupted" in run.error
    assert db.recover_interrupted_runs() == 0
    assert db.qa_counts() == (0, 1)
