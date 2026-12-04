# Test report — Nexora Studio 1.0.0

**Date:** 2026-12-04
**Command:** `python -m pytest -q`
**Result:** `53 passed`

## Environment used for this run

| Item | Value |
|---|---|
| OS | Linux (Android/Termux) |
| Python | 3.14.10 |
| pytest | 9.2.0 |
| aiohttp | 3.14.5 |
| PySide6 | not installable on this platform |
| Playwright | not installed on this platform |

## What was actually executed

| Area | Tests | Result |
|---|---|---|
| Proxy parsing: HTTP/HTTPS/SOCKS, auth, NST, IPv6, CSV, JSON, validation, de-duplication, export redaction | 22 | pass |
| SQLite: insert/de-dupe, status aggregation, latest-check selection, cascade delete, QA runs, crash recovery, allow-list, no plaintext passwords | 9 | pass |
| Credential redaction, keyring fallback, JSON log formatting | 5 | pass |
| Settings clamping, persistence, corrupt-file fallback | 4 | pass |
| QA host parsing, URL normalisation, allow-list enforcement, blocked host without browser | 5 | pass |
| Checker: connection refused, SOCKS failure, batch progress, stop event, IP extraction | 5 | pass |
| System sampler smoke test | 1 | pass |
| Extras (misc core) | 2 | pass |

## Not executable in this environment

- The PySide6 GUI: no Qt wheels exist for Android/aarch64 in this package
  environment, so window construction and interaction were reviewed statically,
  not executed here.
- Playwright browser runs: Chromium download and launch are Windows/desktop
  operations.
- PyInstaller build, Inno Setup compilation, and the GitHub Actions workflow:
  they require a Windows runner.

These are exercised by `build.bat` and `.github/workflows/build-windows.yml`,
both of which run the test suite first and fail the build on any regression.
Run `setup.bat` then `start.bat` on Windows 10/11 x64 to smoke-test the GUI.
