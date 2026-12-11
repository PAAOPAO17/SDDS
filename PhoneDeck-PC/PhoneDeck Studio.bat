@echo off
cd /d "%~dp0"
if exist tray.py (start "" pythonw tray.py --studio) else (start "" PhoneDeck.exe --studio)
