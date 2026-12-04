@echo off
rem ---------------------------------------------------------------
rem  Nexora Studio - one time developer setup on Windows 10/11 x64
rem ---------------------------------------------------------------
setlocal
cd /d "%~dp0"

where python >nul 2>&1
if errorlevel 1 (
    echo Python 3.12 was not found on PATH.
    echo Install it from https://www.python.org/downloads/windows/ and tick "Add python.exe to PATH".
    exit /b 1
)

if not exist .venv (
    echo Creating virtual environment...
    python -m venv .venv || exit /b 1
)

call .venv\Scripts\activate.bat || exit /b 1
python -m pip install --upgrade pip wheel
python -m pip install -r requirements-dev.txt || exit /b 1

echo Installing Chromium for Playwright...
python -m playwright install chromium || exit /b 1

echo.
echo Setup complete. Start the app with start.bat
exit /b 0
