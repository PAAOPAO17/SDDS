@echo off
cd /d "%~dp0"
pip install -r requirements.txt pyinstaller || goto :err
python make_icon.py || goto :err
pyinstaller --noconfirm --windowed --name PhoneDeck --icon icon.ico --collect-all androidtvremote2 --collect-all winsdk --collect-all pyaudiowpatch --collect-all tkinterdnd2 --hidden-import pyautogui --hidden-import PIL.ImageGrab --hidden-import PIL.ImageTk tray.py || goto :err
for %%f in (index.html files.html music.html idle.html tv.html edit.html theme.js palettes.json buttons.json README-PC.txt requirements.txt "PhoneDeck Studio.bat") do copy /y %%f dist\PhoneDeck\ >nul
xcopy /e /i /y plugins dist\PhoneDeck\plugins >nul
if exist PhoneDeck-Phone.apk copy /y PhoneDeck-Phone.apk dist\PhoneDeck\ >nul
if exist PhoneDeckapp.apk copy /y PhoneDeckapp.apk dist\PhoneDeck\ >nul
echo.
echo Built: dist\PhoneDeck\PhoneDeck.exe  (copy the whole PhoneDeck folder wherever you like)
pause
goto :eof
:err
echo Build failed - see the messages above.
pause
