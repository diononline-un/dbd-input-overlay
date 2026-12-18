@echo off
setlocal
cd /d "%~dp0"

if exist "..\dbd_overlay\__init__.py" cd /d "%~dp0.."

where py >nul 2>nul
if %errorlevel% neq 0 (
    echo Python 3.11+ was not found. Install it from https://www.python.org/downloads/windows/ or run: winget install Python.Python.3.12
    pause
    exit /b 1
)

if not exist ".venv\Scripts\pythonw.exe" (
    echo Setting up Entity Tracker Desktop Overlays virtual environment...
    py -3 -m venv .venv
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install ".[windows]"
)

start "" ".venv\Scripts\pythonw.exe" -m dbd_overlay %*
