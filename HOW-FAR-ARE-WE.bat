@echo off
cd /d "%~dp0"
echo Progress of the 60 runs:
.venv\Scripts\python.exe -m ruano.helper progress
pause
