@echo off
rem ---------------------------------------------------------------
rem  Nexora Studio - Windows x64 build
rem    build.bat        source + installer, browser NOT bundled
rem    build.bat full   source + installer with Chromium bundled
rem ---------------------------------------------------------------
setlocal enabledelayedexpansion
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Run setup.bat first.
    exit /b 1
)
call .venv\Scripts\activate.bat

echo [1/6] Running tests...
python -m pytest -q
if errorlevel 1 (
    echo Tests failed - build aborted.
    exit /b 1
)

echo [2/6] Rendering application icon...
python packaging\make_icon.py || exit /b 1

if /I "%~1"=="full" (
    echo [3/6] Installing Chromium for bundling...
    python -m playwright install chromium || exit /b 1
    set NEXORA_BUNDLE_BROWSER=1
) else (
    echo [3/6] Skipping browser bundle
)

echo [4/6] Building with PyInstaller...
python -m PyInstaller --noconfirm --clean packaging\NexoraStudio.spec
if errorlevel 1 exit /b 1

echo [5/6] Creating portable archive...
if exist "dist\NexoraStudio-Portable.zip" del /q "dist\NexoraStudio-Portable.zip"
powershell -NoProfile -Command "Compress-Archive -Path 'dist\NexoraStudio\*' -DestinationPath 'dist\NexoraStudio-Portable.zip' -CompressionLevel Optimal"
if errorlevel 1 exit /b 1

echo [6/6] Building installer...
where iscc >nul 2>&1
if errorlevel 1 (
    echo Inno Setup 6 not found on PATH. Install it from https://jrsoftware.org/isinfo.php
    echo The portable build is still in dist\NexoraStudio-Portable.zip
) else (
    iscc packaging\installer.iss
    if errorlevel 1 exit /b 1
)

echo.
echo Build complete:
echo   dist\NexoraStudio\NexoraStudio.exe
echo   dist\NexoraStudio-Portable.zip
if exist "dist\NexoraStudio-Setup.exe" echo   dist\NexoraStudio-Setup.exe
exit /b 0
