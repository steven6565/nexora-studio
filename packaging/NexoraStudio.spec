# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Nexora Studio (Windows x64, onedir)."""

import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).resolve()
if ROOT.name.lower() == "packaging":
    ROOT = ROOT.parent
ASSETS = ROOT / "assets"
ICON = ASSETS / "nexora.ico"

datas = [(str(ASSETS), "assets")]
# Playwright ships its Node driver inside the package and needs it at runtime.
datas += collect_data_files("playwright")

if os.environ.get("NEXORA_BUNDLE_BROWSER") == "1":
    browsers = Path(os.environ.get(
        "PLAYWRIGHT_BROWSERS_PATH",
        Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "ms-playwright",
    ))
    if browsers.is_dir():
        datas.append((str(browsers), "ms-playwright"))
    else:
        print(f"warning: NEXORA_BUNDLE_BROWSER=1 but {browsers} does not exist")

hiddenimports = [
    "aiohttp_socks",
    "keyring",
    "keyring.backends.Windows",
    "keyring.backends.null",
    "playwright",
    "playwright.async_api",
]

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "PyQt5", "PyQt6", "PySide2"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NexoraStudio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(ICON) if ICON.exists() else None,
    version=str(ROOT / "packaging" / "version_info.txt"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="NexoraStudio",
)
