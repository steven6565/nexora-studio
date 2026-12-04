@echo off
setlocal
cd /d "%~dp0"

if exist "dist\NexoraStudio\NexoraStudio.exe" (
    start "" "dist\NexoraStudio\NexoraStudio.exe"
    exit /b 0
)

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment missing. Run setup.bat first.
    pause
    exit /b 1
)

call .venv\Scripts\activate.bat
python main.py
