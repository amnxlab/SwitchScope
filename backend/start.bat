@echo off
REM SwitchScope backend launcher
REM Creates venv if missing, installs deps, runs uvicorn.

setlocal
cd /d %~dp0

if not exist venv (
    echo [setup] creating virtual environment...
    python -m venv venv
)

call venv\Scripts\activate.bat

echo [setup] installing dependencies...
python -m pip install --upgrade pip >nul
python -m pip install -r requirements.txt

if not exist config.json (
    echo [setup] seeding config.json from config.example.json
    copy config.example.json config.json >nul
)

echo [run] starting uvicorn on http://localhost:8000
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

endlocal
