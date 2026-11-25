@echo off
setlocal
cd /d "%~dp0"
title WorldWorld AI

set "PORT=8000"
set "APP_URL=http://localhost:%PORT%"
set "PY=.venv\Scripts\python.exe"

rem --- make sure the virtual environment exists ---
if not exist "%PY%" (
    where uv >nul 2>nul
    if errorlevel 1 (
        echo [WorldWorld AI] Neither .venv nor uv was found.
        echo Install uv first: https://docs.astral.sh/uv/getting-started/installation/
        pause
        exit /b 1
    )
    echo [WorldWorld AI] Creating virtual environment and installing dependencies...
    uv sync
    if errorlevel 1 (
        echo [WorldWorld AI] uv sync failed.
        pause
        exit /b 1
    )
)

rem --- open the browser once the server is likely up (skip with --no-browser) ---
if /i not "%~1"=="--no-browser" (
    start "WorldWorld AI" /min cmd /c "timeout /t 3 /nobreak >nul & start %APP_URL%"
)

echo [WorldWorld AI] Starting server on %APP_URL%
echo [WorldWorld AI] Close this window or press Ctrl+C to stop.
echo.

"%PY%" -m uvicorn server:app --port %PORT%
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo [WorldWorld AI] Server exited with code %EXIT_CODE%.
    pause
)
exit /b %EXIT_CODE%
