# Test report — Nexora Studio 1.1.0

**Date:** 2026-12-04
**Command:** `python -m pytest -q`
**Result:** `75 passed, 1 skipped` on this Linux environment (the Ed25519 case is
skipped because `cryptography` is not installed here; it runs on Windows CI).

## Verified locally

- Proxy parsing (all formats, CSV, JSON, NST, validation, de-duplication, export redaction)
- Concurrent checker: failure, progress, stop, SOCKS
- SQLite: CRUD, status aggregation, cascade, QA runs, crash recovery, allow-list,
  1.0 → 1.1 migration, workflows, import stats, dead-proxy cleanup
- Credential redaction, keyring fallback
- Updater: version ordering, channel selection, SHA-256, real HTTP download +
  digest mismatch rejection, SQLite backup, Ed25519
- Workflow validation, template, JSON round-trip
- URL diagnostics against a live local server: 200, 403, Cloudflare challenge,
  429, 500, redirect, redirect-loop, redirect-to-unapproved, timeout, invalid URL
- Session manager lifecycle
- Settings clamping, persistence, update-field preservation

## Not verified in this environment

- PySide6 GUI (no Qt wheels on Android); Windows 3.12 Qt + packaging covered by CI
- Playwright Chromium execution
- PyInstaller / Inno Setup output; Windows code signing

CI (`.github/workflows/build-windows.yml`) runs the suite on Windows 3.12 first
and fails the build on regression, then builds the EXE, installer and pre-release.
