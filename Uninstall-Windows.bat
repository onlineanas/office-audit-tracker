@echo off
rem Double-click this file. Windows asks for permission, then everything is done for you.
net session >nul 2>&1
if %errorlevel% neq 0 (
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0installers\windows\uninstall.ps1"
echo.
pause
