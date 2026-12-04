@echo off
rem Check GitHub for a newer stable/pre-release build using the saved channel.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment missing. Run setup.bat first.
    exit /b 1
)
call .venv\Scripts\activate.bat
python main.py --check-updates
echo.
echo To install: open Nexora Studio - Settings - Application updates - Check for updates.
pause
