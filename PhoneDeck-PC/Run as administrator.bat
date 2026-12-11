@echo off
rem One-time setup: PhoneDeck starts as administrator with Windows (needed to connect/disconnect single Bluetooth devices).
net session >nul 2>&1 || (powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs" & exit /b)
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0admin-setup.ps1" || echo Something failed - is Python installed? (run install.bat first)
pause
