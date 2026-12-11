@echo off
cd /d "%~dp0"
if exist PhoneDeck.exe (start "" PhoneDeck.exe --studio) else (start "" pythonw tray.py --studio)
