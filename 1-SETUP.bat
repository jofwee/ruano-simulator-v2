@echo off
cd /d "%~dp0"
echo Installing everything this project needs. This takes about 10 minutes and needs internet.
echo.
where python >nul 2>nul || (echo Python 3.12 is not installed. Go to python.org, download Python 3.12, tick "Add python.exe to PATH", install, then run this again. & pause & exit /b 1)
powershell -ExecutionPolicy Bypass -File tools\setup.ps1
echo.
echo Done. Now run 2-CHECK.bat.
pause
