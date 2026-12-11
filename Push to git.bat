@echo off
setlocal
cd /d "%~dp0"
set REPO=https://github.com/PAAOPAO17/SDDS.git
where git >nul 2>nul || (echo Install Git from https://git-scm.com first. & pause & exit /b 1)
echo This uploads the files in this folder to %REPO%
echo Files already in the repo (like your .github build file) are kept; same-named files are replaced.
if exist "%~dp0PhoneDeckapp.apk" (echo PhoneDeckapp.apk found: it will be uploaded into PhoneDeck-PC.) else (echo No PhoneDeckapp.apk next to this file: the APK in the repo stays as it is.)
set /p OK=Type YES to continue: 
if /i not "%OK%"=="YES" exit /b
set WORK=%TEMP%\pd_push
if exist "%WORK%" rd /s /q "%WORK%"
git clone "%REPO%" "%WORK%" || (echo Could not download the repo. Check the link and that you are signed in to GitHub. & pause & exit /b 1)
robocopy "%~dp0PhoneDeck-PC" "%WORK%\PhoneDeck-PC" /E /XD __pycache__ cache icons wallpapers backup /XF widgets.json features.json voicemod.json settings.json tv.json *.pem studio_ui.txt >nul
robocopy "%~dp0PhoneDeck-Phone" "%WORK%\PhoneDeck-Phone" /E /XD build .gradle >nul
robocopy "%~dp0features" "%WORK%\features" /E >nul
if exist "%~dp0.github" robocopy "%~dp0.github" "%WORK%\.github" /E >nul
copy /y "%~dp0README.md" "%WORK%\" >nul
copy /y "%~dp0GITHUB-AUTO-README.txt" "%WORK%\" >nul
copy /y "%~dp0Push to git.bat" "%WORK%\" >nul
if exist "%~dp0PhoneDeckapp.apk" copy /y "%~dp0PhoneDeckapp.apk" "%WORK%\PhoneDeck-PC\" >nul
pushd "%WORK%"
git add -A
git diff --cached --quiet && (echo Nothing changed since the last upload. & popd & pause & exit /b 0)
git commit -m "PhoneDeck update" || (echo Commit failed. If Git asks who you are: git config --global user.email you@example.com and user.name "Your name" & popd & pause & exit /b 1)
git push || (echo Upload failed. & popd & pause & exit /b 1)
popd
rd /s /q "%WORK%"
echo.
echo Done. Open https://github.com/PAAOPAO17/SDDS/actions to watch the build.
pause
