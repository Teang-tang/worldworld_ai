@echo off
setlocal
cd /d "%~dp0"
title WorldWorld AI - Eval CI
chcp 65001 >nul
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"
set "PY=.venv\Scripts\python.exe"

if not exist "%PY%" (
    where uv >nul 2>nul
    if errorlevel 1 (
        echo [ERROR] Neither .venv nor uv was found.
        echo Install uv first: https://docs.astral.sh/uv/getting-started/installation/
        pause
        exit /b 1
    )
    echo [setup] Creating virtual environment and installing dependencies...
    uv sync
    if errorlevel 1 (
        echo [ERROR] uv sync failed.
        pause
        exit /b 1
    )
)

echo.
echo [1/1] Quality eval ...
echo [info] multi_turn is skipped by default; run eval.run --suite multi_turn to include it.
"%PY%" -m eval.run --suite all --strict --repeat 3 --narrator-repeat 1 --roleplay-repeat 1
set "CODE=%ERRORLEVEL%"

echo.
if "%CODE%"=="0" (
    echo [PASS] Eval CI passed.
) else (
    echo [FAIL] Eval CI failed. See eval\reports\ for details.
)
if /i not "%~1"=="--no-pause" pause
exit /b %CODE%
