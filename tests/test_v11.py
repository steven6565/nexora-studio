from __future__ import annotations

import hashlib
import json
import sqlite3

import pytest

from nexora import updater, workflows
from nexora.sessions import SessionManager
from nexora.storage import Database
from nexora.updater import ReleaseAsset, ReleaseInfo


# --------------------------------------------------------------------- updater
def test_version_ordering():
    assert updater.parse_version("1.2.0") > updater.parse_version("1.1.9")
    assert updater.parse_version("1.1.0-rc.3") < updater.parse_version("1.1.0")
    assert updater.parse_version("v1.1.0-rc.10") > updater.parse_version("1.1.0-rc.2")
    assert updater.is_newer("1.1.0", "1.0.0")
    assert not updater.is_newer("1.0.0", "1.0.0")


def test_select_update_channels():
    stable = ReleaseInfo("1.0.1", "v1.0.1", "s", "", "", False, "")
    pre = ReleaseInfo("1.1.0-rc.1", "v1.1.0-rc.1", "p", "", "", True, "")
    assert updater.select_update([stable, pre], "prerelease", "1.0.0") is pre
    assert updater.select_update([stable, pre], "stable", "1.0.0") is stable
    assert updater.select_update([stable], "stable", "1.0.1") is None


def test_sha256_file(tmp_path):
    target = tmp_path / "x.bin"
    target.write_bytes(b"nexora")
    assert updater.sha256_file(target) == hashlib.sha256(b"nexora").hexdigest()


@pytest.mark.asyncio
async def test_download_asset_with_progress_and_digest(tmp_path):
    from aiohttp import web

    payload = b"x" * 300_000
    digest = hashlib.sha256(payload).hexdigest()

    async def handler(request):
        return web.Response(body=payload, content_type="application/octet-stream")

    app = web.Application()
    app.router.add_get("/file", handler)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    try:
        asset = ReleaseAsset("f.bin", f"http://127.0.0.1:{port}/file",
                             size=len(payload), digest=f"sha256:{digest}")
        seen = []
        out = await updater.download_asset(asset, tmp_path / "f.bin",
                                           progress=lambda done, total: seen.append(done))
        assert out.read_bytes() == payload
        assert seen and seen[-1] == len(payload)
        bad = ReleaseAsset("f.bin", f"http://127.0.0.1:{port}/file", size=len(payload),
                           digest="sha256:" + "0" * 64)
        with pytest.raises(RuntimeError):
            await updater.download_asset(bad, tmp_path / "bad.bin")
        assert not (tmp_path / "bad.bin").exists()
    finally:
        await runner.cleanup()


def test_backup_user_data(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    conn = sqlite3.connect(data / "nexora.db")
    conn.execute("CREATE TABLE t(x INTEGER)")
    conn.execute("INSERT INTO t VALUES (7)")
    conn.commit()
    conn.close()
    (data / "settings.json").write_text('{"theme":"dark"}')
    backup = updater.backup_user_data(data, tmp_path / "backups")
    assert (backup / "settings.json").read_text() == '{"theme":"dark"}'
    check = sqlite3.connect(backup / "nexora.db")
    assert check.execute("SELECT x FROM t").fetchone()[0] == 7
    check.close()


def test_ed25519_signature_roundtrip(tmp_path):
    crypto = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ed25519")
    private = crypto.Ed25519PrivateKey.generate()
    public_hex = private.public_key().public_bytes_raw().hex()
    target = tmp_path / "app.bin"
    target.write_bytes(b"release")
    signature = private.sign(b"release")
    assert updater.verify_signature(target, signature, public_hex) is True
    assert updater.verify_signature(target, b"\x00" * 64, public_hex) is False


# -------------------------------------------------------------------- workflows
def test_template_workflow_is_valid():
    flow = workflows.template_workflow()
    assert workflows.validate_workflow(flow) == []
    assert [s.kind for s in flow.steps][0] == "open"


def test_workflow_validation_rejects_bad_steps():
    flow = workflows.Workflow(name="", steps=[
        workflows.WorkflowStep("assert_selector", ""),
        workflows.WorkflowStep("wait", "999999"),
        workflows.WorkflowStep("click", "#x"),
        workflows.WorkflowStep("extract", "nope"),
    ])
    errors = " ".join(workflows.validate_workflow(flow))
    assert "name" in errors
    assert "selector" in errors
    assert "unsupported kind" in errors
    assert "wait must be" in errors
    assert "unknown extract" in errors


def test_workflow_json_roundtrip():
    flow = workflows.template_workflow()
    raw = json.dumps([s.to_dict() for s in flow.steps])
    steps = workflows.workflow_from_json(raw)
    assert len(steps) == len(flow.steps)
    assert steps[2].kind == "assert_selector"
    assert workflows.workflow_from_json("not json") == []


# ---------------------------------------------------------------------- storage
def test_workflow_crud_and_import_stats(tmp_path):
    db = Database(tmp_path / "v11.db")
    try:
        wid = db.save_workflow("Smoke", '[{"kind":"open"}]', "desc")
        assert wid > 0
        rows = db.list_workflows()
        assert rows[0].name == "Smoke" and rows[0].description == "desc"
        db.save_workflow("Renamed", "[]", "", wid)
        assert db.list_workflows()[0].name == "Renamed"
        assert db.delete_workflow(wid) == 1
        assert db.list_workflows() == []

        db.record_import("a.txt", 10, 2, 3)
        db.record_import("b.txt", 4, 0, 1)
        assert db.last_import() == (4, 0, 1)
        assert db.total_invalid_imports() == 4
        assert db.healthcheck()[0] is True
    finally:
        db.close()


def test_dead_proxy_ids_and_kind(tmp_path):
    from nexora.models import ProxyCheckResult
    from nexora.proxy_parser import parse_line

    db = Database(tmp_path / "dead.db")
    try:
        db.add_proxies([parse_line("1.1.1.1:1"), parse_line("2.2.2.2:2")])
        rows = db.list_proxies()
        db.record_check(rows[0].id, ProxyCheckResult(False, error="x"))
        db.record_check(rows[1].id, ProxyCheckResult(True, latency_ms=5, ip="1.1.1.1"))
        assert db.dead_proxy_ids() == [rows[0].id]
        run_id = db.start_qa_run("https://example.com", kind="workflow", workflow_name="Smoke")
        db.finish_qa_run(run_id, status="passed", ok=True)
        run = db.list_qa_runs(kind="workflow")[0]
        assert run.workflow_name == "Smoke" and run.kind == "workflow"
    finally:
        db.close()


def test_old_database_is_migrated(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE TABLE qa_runs (id INTEGER PRIMARY KEY, url TEXT, started_at TEXT,"
        " finished_at TEXT, status TEXT, ok INTEGER, title TEXT, http_status INTEGER,"
        " console_errors INTEGER, duration_ms INTEGER, screenshot_path TEXT, error TEXT);"
    )
    conn.execute("INSERT INTO qa_runs(url, started_at, status) VALUES('https://a','t','passed')")
    conn.commit()
    conn.close()
    db = Database(path)
    try:
        columns = {row[1] for row in db._conn.execute("PRAGMA table_info(qa_runs)")}
        assert {"kind", "workflow_name"} <= columns
        assert db.list_qa_runs()[0].kind == "check"
    finally:
        db.close()


# --------------------------------------------------------------------- sessions
def test_session_manager_lifecycle():
    manager = SessionManager()
    session = manager.create("Smoke", "https://example.com")
    assert session.id == 1 and session.active
    manager.update(session.id, state="running", progress="Step 1")
    manager.pause(session.id, True)
    assert manager.get(session.id).state == "paused"
    manager.pause(session.id, False)
    assert manager.get(session.id).state == "running"
    manager.finish(session.id, "passed", screenshot="/x.png")
    assert not manager.active()
    assert manager.get(session.id).screenshot == "/x.png"
    assert manager.stop(session.id) is False
