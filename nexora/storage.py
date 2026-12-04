"""SQLite persistence.

One connection guarded by a lock: writes happen on short-lived worker threads and
on the UI thread, and SQLite in WAL mode handles this comfortably. Passwords are
never stored here — only `has_password` and a keyring reference.
"""

from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Literal

from .models import ProxyCheckResult, ProxyEndpoint, ProxyProtocol

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS proxies (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    protocol      TEXT    NOT NULL,
    host          TEXT    NOT NULL,
    port          INTEGER NOT NULL,
    username      TEXT    NOT NULL DEFAULT '',
    has_password  INTEGER NOT NULL DEFAULT 0,
    credential_ref TEXT   NOT NULL DEFAULT '',
    source        TEXT    NOT NULL DEFAULT '',
    created_at    TEXT    NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_proxy_identity
    ON proxies(protocol, lower(host), port, lower(username));

CREATE TABLE IF NOT EXISTS proxy_checks (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    proxy_id   INTEGER NOT NULL REFERENCES proxies(id) ON DELETE CASCADE,
    checked_at TEXT    NOT NULL,
    ok         INTEGER NOT NULL,
    latency_ms INTEGER,
    ip         TEXT    NOT NULL DEFAULT '',
    country    TEXT    NOT NULL DEFAULT '',
    city       TEXT    NOT NULL DEFAULT '',
    isp        TEXT    NOT NULL DEFAULT '',
    error      TEXT    NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_checks_proxy ON proxy_checks(proxy_id, id);

CREATE TABLE IF NOT EXISTS qa_runs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    url             TEXT    NOT NULL,
    started_at      TEXT    NOT NULL,
    finished_at     TEXT,
    status          TEXT    NOT NULL,
    ok              INTEGER NOT NULL DEFAULT 0,
    title           TEXT    NOT NULL DEFAULT '',
    http_status     INTEGER,
    console_errors  INTEGER NOT NULL DEFAULT 0,
    duration_ms     INTEGER,
    screenshot_path TEXT    NOT NULL DEFAULT '',
    error           TEXT    NOT NULL DEFAULT '',
    kind            TEXT    NOT NULL DEFAULT 'check',
    workflow_name   TEXT    NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_qa_started ON qa_runs(started_at);

CREATE TABLE IF NOT EXISTS workflows (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL,
    description TEXT    NOT NULL DEFAULT '',
    steps       TEXT    NOT NULL DEFAULT '[]',
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS import_stats (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    source     TEXT    NOT NULL DEFAULT '',
    added      INTEGER NOT NULL DEFAULT 0,
    duplicates INTEGER NOT NULL DEFAULT 0,
    invalid    INTEGER NOT NULL DEFAULT 0,
    created_at TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS allowed_sites (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    host       TEXT NOT NULL UNIQUE,
    label      TEXT NOT NULL DEFAULT '',
    approved_at TEXT NOT NULL
);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class ProxyRow:
    id: int
    protocol: str
    host: str
    port: int
    username: str
    has_password: bool
    credential_ref: str
    source: str
    created_at: str
    check_ok: int | None
    latency_ms: int | None
    ip: str
    country: str
    city: str
    isp: str
    check_error: str
    checked_at: str

    @property
    def status(self) -> Literal["active", "inactive", "unchecked"]:
        if self.check_ok is None:
            return "unchecked"
        return "active" if self.check_ok else "inactive"

    @property
    def endpoint(self) -> ProxyEndpoint:
        return ProxyEndpoint(
            host=self.host, port=self.port,
            protocol=ProxyProtocol.coerce(self.protocol),
            username=self.username or None,
        )


@dataclass
class QaRunRow:
    id: int
    url: str
    started_at: str
    finished_at: str
    status: str
    ok: bool
    title: str
    http_status: int | None
    console_errors: int
    duration_ms: int | None
    screenshot_path: str
    error: str
    kind: str
    workflow_name: str


@dataclass
class Counts:
    total: int = 0
    active: int = 0
    inactive: int = 0
    unchecked: int = 0

    @property
    def checked(self) -> int:
        return self.active + self.inactive


@dataclass
class WorkflowRow:
    id: int
    name: str
    description: str
    steps_json: str
    updated_at: str


class Database:
    def __init__(self, path: Path | str) -> None:
        self.path = str(path)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False, timeout=30)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.executescript(_SCHEMA)
            self._ensure_columns()
            self._conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            self._conn.commit()

    def _ensure_columns(self) -> None:
        """Migrate databases created by 1.0 (additive only)."""
        columns = {row[1] for row in self._conn.execute("PRAGMA table_info(qa_runs)")}
        if "kind" not in columns:
            self._conn.execute("ALTER TABLE qa_runs ADD COLUMN kind TEXT NOT NULL DEFAULT 'check'")
        if "workflow_name" not in columns:
            self._conn.execute("ALTER TABLE qa_runs ADD COLUMN workflow_name TEXT NOT NULL DEFAULT ''")
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS update_backups ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT NOT NULL, version TEXT NOT NULL,"
            " created_at TEXT NOT NULL)"
        )

    # ------------------------------------------------------------------ proxies
    def add_proxies(self, endpoints: Iterable[ProxyEndpoint], source: str = "",
                    credential_store=None) -> tuple[int, int]:
        """Insert endpoints. Returns (added, duplicates)."""
        added = 0
        duplicates = 0
        now = utc_now()
        with self._lock:
            cur = self._conn.cursor()
            for endpoint in endpoints:
                ref = ""
                has_password = 0
                if endpoint.username and endpoint.password:
                    if credential_store is not None:
                        ref = credential_store.ref_for(endpoint.key)
                        credential_store.set_password(ref, endpoint.password)
                    has_password = 1
                try:
                    cur.execute(
                        "INSERT INTO proxies(protocol, host, port, username, has_password,"
                        " credential_ref, source, created_at) VALUES(?,?,?,?,?,?,?,?)",
                        (endpoint.protocol.value, endpoint.host, endpoint.port,
                         endpoint.username or "", has_password, ref, source, now),
                    )
                    added += 1
                except sqlite3.IntegrityError:
                    duplicates += 1
            self._conn.commit()
        return added, duplicates

    def _proxy_select(self) -> str:
        return """
            WITH latest AS (
                SELECT * FROM proxy_checks
                WHERE id IN (SELECT MAX(id) FROM proxy_checks GROUP BY proxy_id)
            )
            SELECT p.*, l.ok AS check_ok, l.latency_ms, l.ip, l.country, l.city,
                   l.isp, l.error AS check_error, l.checked_at
            FROM proxies p LEFT JOIN latest l ON l.proxy_id = p.id
        """

    @staticmethod
    def _to_proxy_row(row: sqlite3.Row) -> ProxyRow:
        keys = row.keys()

        def text(name: str) -> str:
            # SQLite can hand back NULL even when the schema has a default;
            # normalize once here so the UI never calls len(None).
            if name not in keys:
                return ""
            value = row[name]
            return value if isinstance(value, str) else ("" if value is None else str(value))

        def number(name: str):
            if name not in keys:
                return None
            value = row[name]
            try:
                return None if value is None else int(value)
            except (TypeError, ValueError):
                return None

        return ProxyRow(
            id=int(row["id"]),
            protocol=text("protocol") or "http",
            host=text("host"),
            port=number("port") or 0,
            username=text("username"),
            has_password=bool(row["has_password"]),
            credential_ref=text("credential_ref"),
            source=text("source"),
            created_at=text("created_at"),
            check_ok=number("check_ok"),
            latency_ms=number("latency_ms"),
            ip=text("ip"),
            country=text("country"),
            city=text("city"),
            isp=text("isp"),
            check_error=text("check_error"),
            checked_at=text("checked_at"),
        )

    def list_proxies(self, search: str = "", status: str = "all", limit: int = 2000,
                     offset: int = 0) -> list[ProxyRow]:
        where: list[str] = []
        params: list = []
        if search:
            where.append("(p.host LIKE ? OR p.source LIKE ? OR l.country LIKE ?)")
            like = f"%{search}%"
            params += [like, like, like]
        if status == "active":
            where.append("l.ok = 1")
        elif status == "inactive":
            where.append("l.ok = 0")
        elif status == "unchecked":
            where.append("l.ok IS NULL")
        base = self._proxy_select()
        if where:
            base += " WHERE " + " AND ".join(where)
        base += " ORDER BY p.id DESC LIMIT ? OFFSET ?"
        params += [limit, offset]
        with self._lock:
            rows = self._conn.execute(base, params).fetchall()
        return [self._to_proxy_row(r) for r in rows]

    def get_proxies(self, ids: Iterable[int]) -> list[ProxyRow]:
        ids = [int(i) for i in ids]
        if not ids:
            return []
        marks = ",".join("?" for _ in ids)
        sql = self._proxy_select() + f" WHERE p.id IN ({marks})"
        with self._lock:
            rows = self._conn.execute(sql, ids).fetchall()
        return [self._to_proxy_row(r) for r in rows]

    def delete_proxies(self, ids: Iterable[int]) -> int:
        ids = [int(i) for i in ids]
        if not ids:
            return 0
        marks = ",".join("?" for _ in ids)
        with self._lock:
            cur = self._conn.execute(f"DELETE FROM proxies WHERE id IN ({marks})", ids)
            self._conn.commit()
        return cur.rowcount

    def dead_proxy_ids(self) -> list[int]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT p.id FROM proxies p JOIN ("
                "  SELECT proxy_id, ok FROM proxy_checks WHERE id IN"
                "  (SELECT MAX(id) FROM proxy_checks GROUP BY proxy_id)"
                ") l ON l.proxy_id = p.id WHERE l.ok = 0"
            ).fetchall()
        return [int(r[0]) for r in rows]

    def record_check(self, proxy_id: int, result: ProxyCheckResult) -> None:
        geo = result.geo
        with self._lock:
            self._conn.execute(
                "INSERT INTO proxy_checks(proxy_id, checked_at, ok, latency_ms, ip, country,"
                " city, isp, error) VALUES(?,?,?,?,?,?,?,?,?)",
                (proxy_id, result.checked_at or utc_now(), int(result.ok), result.latency_ms,
                 result.ip, geo.country if geo else "", geo.city if geo else "",
                 geo.isp if geo else "", result.error[:500]),
            )
            self._conn.commit()

    def counts(self) -> Counts:
        with self._lock:
            total = self._conn.execute("SELECT COUNT(*) FROM proxies").fetchone()[0]
            rows = self._conn.execute(
                "SELECT l.ok, COUNT(*) FROM proxies p LEFT JOIN ("
                "  SELECT proxy_id, ok FROM proxy_checks WHERE id IN"
                "  (SELECT MAX(id) FROM proxy_checks GROUP BY proxy_id)"
                ") l ON l.proxy_id = p.id GROUP BY l.ok"
            ).fetchall()
        out = Counts(total=total)
        for ok, count in rows:
            if ok is None:
                out.unchecked += count
            elif ok:
                out.active += count
            else:
                out.inactive += count
        return out

    def average_latency(self) -> float | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT AVG(latency_ms) FROM proxy_checks WHERE ok=1 AND latency_ms IS NOT NULL"
            ).fetchone()
        return round(float(row[0]), 1) if row and row[0] is not None else None

    # ------------------------------------------------------------------ QA runs
    def start_qa_run(self, url: str, kind: str = "check", workflow_name: str = "") -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO qa_runs(url, started_at, status, kind, workflow_name) VALUES(?,?,?,?,?)",
                (url, utc_now(), "running", kind, workflow_name),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def finish_qa_run(self, run_id: int, *, status: str, ok: bool, title: str = "",
                      http_status: int | None = None, console_errors: int = 0,
                      duration_ms: int | None = None, screenshot_path: str = "",
                      error: str = "") -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE qa_runs SET finished_at=?, status=?, ok=?, title=?, http_status=?,"
                " console_errors=?, duration_ms=?, screenshot_path=?, error=? WHERE id=?",
                (utc_now(), status, int(ok), title, http_status, console_errors,
                 duration_ms, screenshot_path, error[:1000], run_id),
            )
            self._conn.commit()

    def list_qa_runs(self, limit: int = 200, kind: str | None = None) -> list[QaRunRow]:
        with self._lock:
            if kind:
                rows = self._conn.execute(
                    "SELECT * FROM qa_runs WHERE kind=? ORDER BY id DESC LIMIT ?", (kind, limit)
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM qa_runs ORDER BY id DESC LIMIT ?", (limit,)
                ).fetchall()
        return [
            QaRunRow(
                id=r["id"], url=r["url"], started_at=r["started_at"],
                finished_at=r["finished_at"] or "", status=r["status"], ok=bool(r["ok"]),
                title=r["title"], http_status=r["http_status"],
                console_errors=r["console_errors"], duration_ms=r["duration_ms"],
                screenshot_path=r["screenshot_path"], error=r["error"],
                kind=r["kind"] if "kind" in r.keys() else "check",
                workflow_name=r["workflow_name"] if "workflow_name" in r.keys() else "",
            )
            for r in rows
        ]

    def qa_counts(self) -> tuple[int, int]:
        """(completed_ok, failed) — only finished runs are counted."""
        with self._lock:
            row = self._conn.execute(
                "SELECT SUM(CASE WHEN status='passed' THEN 1 ELSE 0 END),"
                " SUM(CASE WHEN status IN ('failed','error','cancelled') THEN 1 ELSE 0 END)"
                " FROM qa_runs"
            ).fetchone()
        return int(row[0] or 0), int(row[1] or 0)

    def recover_interrupted_runs(self) -> int:
        """Mark runs left in 'running' state by a crash as failed."""
        with self._lock:
            cur = self._conn.execute(
                "UPDATE qa_runs SET status='error', ok=0, finished_at=?,"
                " error='interrupted by an application exit' WHERE status='running'",
                (utc_now(),),
            )
            self._conn.commit()
            return cur.rowcount

    # ------------------------------------------------------------ import stats
    def record_import(self, source: str, added: int, duplicates: int, invalid: int) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO import_stats(source, added, duplicates, invalid, created_at)"
                " VALUES(?,?,?,?,?)",
                (source, int(added), int(duplicates), int(invalid), utc_now()),
            )
            self._conn.commit()

    def last_import(self) -> tuple[int, int, int] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT added, duplicates, invalid FROM import_stats ORDER BY id DESC LIMIT 1"
            ).fetchone()
        return (int(row[0]), int(row[1]), int(row[2])) if row else None

    def total_invalid_imports(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COALESCE(SUM(invalid),0) FROM import_stats").fetchone()
        return int(row[0] or 0)

    # -------------------------------------------------------------- workflows
    def save_workflow(self, name: str, steps_json: str, description: str = "",
                      workflow_id: int | None = None) -> int:
        now = utc_now()
        with self._lock:
            if workflow_id:
                self._conn.execute(
                    "UPDATE workflows SET name=?, description=?, steps=?, updated_at=? WHERE id=?",
                    (name.strip(), description.strip(), steps_json, now, int(workflow_id)),
                )
                self._conn.commit()
                return int(workflow_id)
            cur = self._conn.execute(
                "INSERT INTO workflows(name, description, steps, created_at, updated_at)"
                " VALUES(?,?,?,?,?)",
                (name.strip(), description.strip(), steps_json, now, now),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def list_workflows(self) -> list["WorkflowRow"]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM workflows ORDER BY id DESC").fetchall()
        return [WorkflowRow(id=r["id"], name=r["name"], description=r["description"],
                            steps_json=r["steps"], updated_at=r["updated_at"]) for r in rows]

    def delete_workflow(self, workflow_id: int) -> int:
        with self._lock:
            cur = self._conn.execute("DELETE FROM workflows WHERE id=?", (int(workflow_id),))
            self._conn.commit()
        return cur.rowcount

    # ---------------------------------------------------------------- health
    def healthcheck(self) -> tuple[bool, str]:
        try:
            with self._lock:
                quick = self._conn.execute("PRAGMA quick_check").fetchone()[0]
                proxies = self._conn.execute("SELECT COUNT(*) FROM proxies").fetchone()[0]
                runs = self._conn.execute("SELECT COUNT(*) FROM qa_runs").fetchone()[0]
                flows = self._conn.execute("SELECT COUNT(*) FROM workflows").fetchone()[0]
            ok = str(quick).lower() == "ok"
            return ok, (f"quick_check={quick}; {proxies:,} proxies, {runs:,} runs, "
                        f"{flows:,} workflows at {self.path}")
        except Exception as exc:  # noqa: BLE001
            return False, f"{type(exc).__name__}: {exc}"

    # -------------------------------------------------------------- allow-list
    def add_allowed_site(self, host: str, label: str = "") -> None:
        host = host.strip().lower()
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO allowed_sites(host, label, approved_at) VALUES(?,?,?)",
                (host, label, utc_now()),
            )
            self._conn.commit()

    def remove_allowed_site(self, host: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM allowed_sites WHERE host=?", (host.strip().lower(),))
            self._conn.commit()

    def allowed_sites(self) -> list[tuple[str, str]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT host, label FROM allowed_sites ORDER BY host"
            ).fetchall()
        return [(r["host"], r["label"]) for r in rows]

    def is_allowed(self, host: str) -> bool:
        host = host.strip().lower()
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM allowed_sites WHERE host=?", (host,)
            ).fetchone()
        return row is not None

    def close(self) -> None:
        with self._lock:
            if self._conn is None:
                return
            self._conn.close()
            self._conn = None
