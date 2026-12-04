# Changelog

All notable changes are documented here. Versions follow [SemVer](https://semver.org/).

## [1.2.1] — 2026-12-04

### Fixed

- **Proxy Manager crash** `TypeError: object of type 'NoneType' has no len()`.
  Row text fields are now normalized from SQLite `NULL` to `""` in
  `Database._to_proxy_row()`, so table refresh never calls `len(None)`.
- Manual/import paths tolerate `None`, empty and whitespace input
  (`parse_any`, `parse_text`, `parse_json`).
- Proxy import/refresh callbacks guard against `None` reports/rows/results.
- Proxy action buttons moved from a fixed toolbar to a responsive 4×2 grid so
  they no longer clip on narrow windows.
- Authenticated proxy regression coverage for HTTP, HTTPS, SOCKS4, SOCKS5 and
  NST gateway imports (username/password/protocol preserved, dedupe by identity,
  password stored only in the keyring and absent from the DB/export).

## [1.2.0] — 2026-12-04

### Fixed

- **Startup crash** `AttributeError: 'ProxiesPage' object has no attribute 'enter_btn'`.
  The “Enter proxies” and “Remove dead” buttons were referenced by the toolbar and
  `_set_busy()` before being created. Both are now instantiated with working
  handlers (bulk/single paste import and dead-proxy cleanup).
- Idempotent database shutdown; updater stops workers and closes the database
  before install/restart.
- Update panel no longer discards channel/auto-check settings on Save.
- URL diagnostics no longer treats an empty allow-list as “allow everything”.
- Hostname validation rejects whitespace/invalid hosts before network calls.
- `packaging/installer.iss` version was stale at 1.0.0; now generated as 1.2.0.

### Added

- Qt smoke tests that construct the main window and every page, call
  `ProxiesPage._set_busy()` (the crash path), exercise navigation and the
  workflow editor. Skipped only where PySide6 is unavailable.
- `tools/audit_attributes.py` static audit for widget attributes read but never
  assigned; runs in CI and `build.bat`.
- `update.bat` and `python main.py --check-updates` for channel-aware update checks.
- `SHA256SUMS.txt` generated for every Windows artifact and attached to releases.
- CI now runs the attribute audit and Qt smoke tests before packaging, and the
  release job only runs after a successful Windows build.

## [1.1.0] — 2026-12-04

### Added

- **GitHub automatic updates** — Check for updates, stable/pre-release channels,
  current/available version, changelog, download progress, SHA-256 integrity,
  optional Ed25519 publisher signature, pre-update SQLite backup, install and
  restart. Windows-only install; rollback uses the retained backup.
- **Advanced proxy manager** — Enter proxies dialog (single + bulk, auto-detect,
  CSV/JSON/NST), invalid counts, Test all/Test selected, Remove dead, export,
  HTTP/HTTPS/SOCKS4/SOCKS5 + NST, total/active/inactive/unchecked display.
- **Workflow builder** — allow-listed QA workflows with open/wait/assert-selector/
  assert-text/screenshot/extract steps; add/remove/reorder; professional editor.
- **Session manager** — start/pause/resume/stop/stop-all, concurrency cap,
  per-session progress + error, live preview (latest capture), cleanup, history.
- **URL diagnostics** — validate URL, DNS, TLS, timeout, redirects, HTTP 403,
  Cloudflare challenge detection, approved-domain revalidation after redirects,
  actionable explanations; blocked requests stop; never bypass.
- **System health dashboard** — CPU, RAM, network, browser engine, database,
  disk, uptime, test counts, update service, Run health check + report.
- SQLite additive migration (kind/workflow tables), workflow persistence.
- 76 tests (adds updater, workflows, URL diagnostics, storage migration, sessions).

Still intentionally absent: click/scroll/refresh automation, proxy rotation,
multi-tab engagement, ad interaction, signature/credential spoofing.

## [1.0.0] — 2026-12-04

### Added

- PySide6 desktop shell with sidebar navigation, dark/light themes, animated page
  transitions and a live dashboard.
- Proxy import engine: HTTP, HTTPS, SOCKS4, SOCKS5, authenticated proxies and the
  NST Gateway format; TXT and JSON input; per-line format auto-detection;
  duplicate removal; validation report.
- Concurrent proxy diagnostics with configurable timeout/concurrency, exit-IP
  lookup, country/city/ISP enrichment, latency measurement and structured errors.
- Credential handling through the OS keyring. Passwords are never stored in
  SQLite; log output is scrubbed of `user:password` patterns.
- SQLite storage (WAL) for proxies, check history, QA runs and approved sites.
- Website QA engine (Playwright Chromium): allow-listed hosts only, HTTP status,
  title, console errors, optional selector assertion, screenshots, timeouts and
  saved execution history.
- Structured JSON-lines logging with rotation, crash handler and `faulthandler`
  dump.
- Windows packaging: PyInstaller onedir build, Inno Setup installer, portable
  ZIP, icon generation, batch scripts and a GitHub Actions release workflow.
- 53 automated tests covering parsing, storage, credential redaction, config,
  QA authorisation and network failure handling.
