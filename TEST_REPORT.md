# Test report — Nexora Studio 1.2.0

**Date:** 2026-12-04
**Command:** `python -m pytest -q`

## Local Linux environment

- `75 passed, 2 skipped` — the two skips are the Ed25519 signature case
  (`cryptography` not installed here) and the Qt smoke test (PySide6 has no
  wheel for this Android/Termux host).
- `python tools/audit_attributes.py` → `attribute audit: clean`.
- `python -m compileall nexora main.py` → success.

## CI (Windows 10/11 x64, Python 3.12)

Runs before packaging and is required by the release job:

- static attribute audit
- full pytest suite **including** `tests/test_ui_smoke.py`
- PyInstaller build, Inno Setup installer, portable ZIP, SHA-256 checksums
- release publish only when the build job succeeds

## Regression covered

`tests/test_ui_smoke.py` constructs `MainWindow` and all six pages, asserts
`ProxiesPage.enter_btn` / `remove_dead_btn` exist, calls `_set_busy(True/False)`
(the v1.1.0 crash line), switches every route, refreshes pages, edits and saves
a workflow, and constructs the proxy entry dialog.

## Not verified on this host

- Launching the GUI interactively (no Qt/display on Android).
- Chromium page execution against a live site.
- Installer/portable EXE execution and upgrade from v1.1.0 — produced by CI.
- Code signing (artifacts are unsigned).
