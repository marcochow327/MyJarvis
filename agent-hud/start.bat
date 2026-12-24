@echo off
cd /d "%~dp0"
start /min "AgentHUD-Server" cmd /k "node --watch server.js"
timeout /t 1 /nobreak >nul
set "CHROME=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
if not exist "%CHROME%" set "CHROME=%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"
if not exist "%CHROME%" set "CHROME=%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"
if exist "%CHROME%" (
  start "" "%CHROME%" --app=http://localhost:3456
) else (
  start "" msedge --app=http://localhost:3456
)