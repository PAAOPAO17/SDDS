@echo off
rem Undo "Run as administrator": PhoneDeck goes back to a normal program.
net session >nul 2>&1 || (powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs" & exit /b)
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0admin-setup.ps1" -Undo
pause
