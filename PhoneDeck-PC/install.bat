@echo off
cd /d "%~dp0"
pip install -r requirements.txt || goto :err
schtasks /create /tn PhoneDeck /tr "pythonw \"%~dp0tray.py\"" /sc onlogon /f
start "" pythonw "%~dp0tray.py"
echo Done. PhoneDeck now starts with Windows (tray icon near the clock).
goto :eof
:err
echo Python/pip not found or a package failed. Install Python 3.12 (tick "Add to PATH") and try again.
pause
