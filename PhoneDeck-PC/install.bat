@echo off
cd /d "%~dp0"
pip install -r requirements.txt || goto :err
rem start with Windows from the source files (after this, updates only need a restart, never a rebuild)
reg add HKCU\Software\Microsoft\Windows\CurrentVersion\Run /v PhoneDeck /t REG_SZ /d "pythonw \"%~dp0tray.py\"" /f >nul
schtasks /delete /tn PhoneDeck /f >nul 2>&1
echo 1> "%~dp0.first_run_done"
start "" pythonw "%~dp0tray.py"
echo Done. PhoneDeck now runs from these files and starts with Windows (tray icon near the clock).
echo To update later: drag the new PhoneDeck-PC.zip onto PhoneDeck Studio, then press Restart. No rebuild.
goto :eof
:err
echo Python/pip not found or a package failed. Install Python 3.12 (tick "Add to PATH") and try again.
pause
