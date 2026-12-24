@echo off
title Jarvis Desktop (Local Cantonese)
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo [錯誤] 找不到 .venv\Scripts\python.exe
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m ultron.jarvis_desktop %*
if errorlevel 1 (
  echo.
  pause
  exit /b 1
)
