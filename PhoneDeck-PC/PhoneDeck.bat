@echo off
setlocal EnableExtensions
cd /d "%~dp0"
rem ===== PhoneDeck: the one file to open. Double-click for the menu, or:  PhoneDeck.bat start|studio|diagnose|install|admin|user|build|clean =====
set "PORT=38765"
if exist tray.py (set "RUN=pythonw tray.py" & set "RUNC=python tray.py") else if exist PhoneDeck.exe (set "RUN=PhoneDeck.exe" & set "RUNC=PhoneDeck.exe") else (set "RUN=dist\PhoneDeck\PhoneDeck.exe" & set "RUNC=dist\PhoneDeck\PhoneDeck.exe")
if not "%~1"=="" goto %~1

:menu
cls
echo.
echo    PhoneDeck
echo    ---------
echo    1  Start PhoneDeck and open DECK       (starts by itself in 10 seconds)
echo    2  Open DECK only
echo    3  Check for problems (Diagnose)
echo    4  Install: packages + start with Windows
echo    5  Run as administrator (Bluetooth device control)
echo    6  Back to normal user
echo    7  Build PhoneDeck.exe (optional)
echo    8  Clean up old files
echo.
choice /c 12345678 /n /t 10 /d 1 /m "   Choose 1-8: "
if errorlevel 8 goto clean
if errorlevel 7 goto build
if errorlevel 6 goto user
if errorlevel 5 goto admin
if errorlevel 4 goto install
if errorlevel 3 goto diagnose
if errorlevel 2 goto studio
goto start

:start
curl -s -m 2 -o nul http://127.0.0.1:%PORT%/api/sync || start "" %RUN%
goto studio

:studio
if "%RUN%"=="pythonw tray.py" (start "" pythonw tray.py --studio) else (start "" %RUN% --studio)
exit /b

:diagnose
%RUNC% --diagnose
exit /b

:install
pip install -r requirements.txt || goto :pyerr
rem start with Windows from the source files (updates then only need a restart, never a rebuild)
reg add HKCU\Software\Microsoft\Windows\CurrentVersion\Run /v PhoneDeck /t REG_SZ /d "pythonw \"%~dp0tray.py\"" /f >nul
schtasks /delete /tn PhoneDeck /f >nul 2>&1
echo 1> "%~dp0.first_run_done"
start "" pythonw "%~dp0tray.py"
echo.
echo Done. PhoneDeck now starts with Windows (tray icon near the clock). To update: drag the update zip onto DECK.
pause
exit /b
:pyerr
echo Python/pip not found or a package failed. Install Python 3.12 (tick "Add to PATH") and try again.
pause
exit /b

:admin
net session >nul 2>&1 || (powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList 'admin' -Verb RunAs" & exit /b)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0admin-setup.ps1" || echo Something failed - is Python installed? (choose 4 first)
pause
exit /b

:user
net session >nul 2>&1 || (powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList 'user' -Verb RunAs" & exit /b)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0admin-setup.ps1" -Undo
pause
exit /b

:build
pip install -r requirements.txt pyinstaller || goto :pyerr
python make_icon.py || goto :builderr
pyinstaller --noconfirm --windowed --name PhoneDeck --icon icon.ico --collect-all androidtvremote2 --collect-all winsdk --collect-all pyaudiowpatch --collect-all tkinterdnd2 --hidden-import pyautogui --hidden-import PIL.ImageGrab --hidden-import PIL.ImageTk tray.py || goto :builderr
for %%f in (index.html files.html music.html idle.html tv.html edit.html theme.js palettes.json buttons.json README-PC.txt requirements.txt PhoneDeck.bat) do copy /y %%f dist\PhoneDeck\ >nul
xcopy /e /i /y plugins dist\PhoneDeck\plugins >nul
if exist PhoneDeck-Phone.apk copy /y PhoneDeck-Phone.apk dist\PhoneDeck\ >nul
if exist PhoneDeckapp.apk copy /y PhoneDeckapp.apk dist\PhoneDeck\ >nul
echo.
echo Built: dist\PhoneDeck\PhoneDeck.exe. Copy the whole PhoneDeck folder wherever you like, and open PhoneDeck.bat in it.
pause
exit /b
:builderr
echo Build failed - see the messages above.
pause
exit /b

:clean
echo.
echo This deletes: build and dist folders (old exe builds), __pycache__, .spec files, the old PhoneDeck.lnk,
echo the old launcher .bat files, and backups older than 14 days. Your buttons, layouts, icons and settings stay.
choice /c YN /n /m "   Continue? (Y/N) "
if errorlevel 2 exit /b
if exist tray.py (rd /s /q build 2>nul & rd /s /q dist 2>nul)
for /d /r %%d in (__pycache__) do @rd /s /q "%%d" 2>nul
del /q *.spec PhoneDeck.lnk "START PhoneDeck.bat" "PhoneDeck Studio.bat" "Diagnose PhoneDeck.bat" "Run as administrator.bat" "Run as normal user.bat" install.bat build_exe.bat 2>nul
if exist backup powershell -NoProfile -Command "Get-ChildItem backup -Recurse -File | Where-Object LastWriteTime -lt (Get-Date).AddDays(-14) | Remove-Item -Force"
echo Done.
pause
exit /b
