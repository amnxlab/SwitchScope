@echo off
REM SwitchScope full bootstrap (root-level)
REM 1. Creates folder structure
REM 2. Seeds backend config
REM 3. Sets up backend venv + deps
REM 4. Sets up frontend deps
REM 5. Prints next steps

setlocal
cd /d %~dp0

echo [setup] creating data folders...
for %%D in (specs quotes bom drawings notes) do (
    if not exist data\%%D mkdir data\%%D
)

echo [setup] seeding backend config.json...
if not exist backend\config.json (
    copy backend\config.example.json backend\config.json >nul
    echo   - created backend\config.json (edit API keys before first sync)
) else (
    echo   - backend\config.json already exists, leaving as-is
)

echo [setup] creating backend venv + installing deps...
pushd backend
if not exist venv (
    python -m venv venv
)
call venv\Scripts\activate.bat
python -m pip install --upgrade pip >nul
python -m pip install -r requirements.txt
popd

echo [setup] creating frontend venv + installing deps...
if exist frontend\package.json (
    pushd frontend
    if not exist node_modules (
        call npm install
    )
    popd
) else (
    echo   - frontend\package.json not found yet; will install after Phase 7
)

echo.
echo [setup] done.
echo   - Backend: cd backend ^&^& start.bat  (http://localhost:8000)
echo   - Frontend: cd frontend ^&^& start.bat (http://localhost:5173)
echo   - Edit backend\config.json to set your LLM provider API key
echo.

endlocal
