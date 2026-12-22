@echo off
title CAR-T Agent - LLM Mode (DeepSeek)
cd /d "%~dp0"

echo ============================================================
echo  CAR-T Treatment Agent  /  LLM extraction mode (DeepSeek)
echo  For SYNTHETIC cases only. For real records use the offline script.
echo  URL : http://127.0.0.1:8123
echo ============================================================
echo.

rem Change the two lines below to use another OpenAI-compatible endpoint.
set "LLM_BASE_URL=https://api.deepseek.com"
set "LLM_MODEL=deepseek-chat"
set "EXTRACTOR=llm"

for /f "usebackq delims=" %%i in (`powershell -NoProfile -Command "$s = Read-Host -AsSecureString 'API Key'; [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))"`) do set "LLM_API_KEY=%%i"

if not defined LLM_API_KEY (
  echo No API key entered, cancelled.
  pause
  exit /b 1
)

echo.
echo Starting server...
echo.

start "" /b cmd /c "ping -n 3 127.0.0.1 >nul & start http://127.0.0.1:8123"

py -3.7 app.py

if errorlevel 1 (
  echo.
  echo Failed to start. Please check:
  echo   1. API key is valid and the account has balance
  echo   2. Port 8123 is not used by another window
  echo.
  pause
)
