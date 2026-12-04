# Changelog

All notable changes are documented here. Versions follow [SemVer](https://semver.org/).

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
