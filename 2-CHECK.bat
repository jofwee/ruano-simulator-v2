@echo off
cd /d "%~dp0"
echo Checking this computer...
echo.
.venv\Scripts\python.exe -m ruano.preflight
echo.
.venv\Scripts\python.exe -m ruano.helper ready
echo.
echo OK = ready. later = the research team has not given this yet. MISSING = needs fixing here.
pause
