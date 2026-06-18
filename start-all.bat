@echo off
REM SwitchScope Desktop App launcher
REM One-click start: ensures venv + deps, builds frontend, then opens native desktop window

setlocal EnableDelayedExpansion
cd /d %~dp0

if not exist backend\venv (
    echo [setup] creating backend virtual environment...
    cd backend
    python -m venv venv
    if errorlevel 1 (
        echo [error] python not found or venv creation failed
        pause
        exit /b 1
    )
    call venv\Scripts\activate.bat
    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt
    cd ..
) else (
    echo [setup] backend venv exists
)

if not exist frontend\node_modules (
    echo [setup] installing frontend dependencies...
    cd frontend
    call npm install
    cd ..
)

echo [setup] building frontend...
cd frontend
call npm run build
if errorlevel 1 (
    echo [error] frontend build failed
    pause
    exit /b 1
)
cd ..

echo [run] starting SwitchScope desktop app...
cd backend
call venv\Scripts\activate.bat
python desktop.py

endlocal
