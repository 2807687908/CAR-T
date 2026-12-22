@echo off
title CAR-T Agent - Offline Rule Mode
cd /d "%~dp0"

echo ============================================================
echo  CAR-T Treatment Agent  /  Offline rule-based mode
echo  Extractor : rule (no network, safe for real records)
echo  URL       : http://127.0.0.1:8123
echo  Close this window to stop the server.
echo ============================================================
echo.

start "" /b cmd /c "ping -n 3 127.0.0.1 >nul & start http://127.0.0.1:8123"

py -3.7 app.py

if errorlevel 1 (
  echo.
  echo Failed to start. Please check:
  echo   1. Python 3.7 is available as "py -3.7"
  echo   2. Port 8123 is not used by another window
  echo.
  pause
)
