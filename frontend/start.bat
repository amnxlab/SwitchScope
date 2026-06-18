@echo off
REM SwitchScope frontend launcher
setlocal
cd /d %~dp0

if not exist node_modules (
    echo [setup] installing npm dependencies...
    call npm install
)

echo [run] starting vite dev server on http://localhost:5173
call npm run dev

endlocal
