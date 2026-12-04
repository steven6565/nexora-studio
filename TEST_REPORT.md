# Test report — Nexora Studio 1.2.1

**Date:** 2026-12-04
**Command:** `python -m pytest -q`

## Local Linux environment

- `89 passed, 2 skipped` (skips: Ed25519 on this host, Qt smoke without PySide6).
- `attribute audit: clean`
- `python -m compileall nexora main.py tools` — success
- `pyflakes` — clean

## New regression coverage (v1.2.1)

- 10 parametrised authenticated imports: HTTP, HTTPS, SOCKS4, SOCKS5, SOCKS5h,
  NST gateway, userinfo-first, four-segment and CSV.
- DB insertion: dedupe by (protocol, host, port, user), password only in keyring,
  never in the database file or export.
- Legacy nullable database (pre-NOT NULL schema): NULL `isp`/`city`/`country`/
  `source`/`username` read as `""`; `len(row.isp)` and full refresh path safe.
- None/empty/whitespace parser input safety.
- Qt smoke test constructs all pages and calls `ProxiesPage._set_busy()`.

## CI / Windows

Workflow runs audit + full suite (including Qt smoke) on Windows 3.12, then
builds EXE/installer/portable, writes `SHA256SUMS.txt`, and only publishes if
the build job succeeds.

## Not verified here

- Interactive GUI launch (no Qt on this host); covered by CI smoke test.
- Live proxy health check through a real authenticated proxy.
- Installer execution / upgrade from v1.2.0; produced by CI and unsigned.
