# Changelog

All notable changes are documented here. Versions follow [SemVer](https://semver.org/).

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
