@echo off
cd /d "%~dp0"
where git >nul 2>nul || (echo Install Git from https://git-scm.com first. & pause & exit /b)
echo This REPLACES everything in https://github.com/PAAOPAO17/SDDS with this folder.
set /p OK=Type YES to continue: 
if /i not "%OK%"=="YES" exit /b
git init
git add .
git commit -m "PhoneDeck: separate PC and Phone projects"
git branch -M main
git remote remove origin 2>nul
git remote add origin https://github.com/PAAOPAO17/SDDS.git
git push -u origin main --force
echo.
echo Done. Open https://github.com/PAAOPAO17/SDDS/actions to watch the build.
pause
