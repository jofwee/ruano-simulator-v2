@echo off
cd /d "%~dp0"
.venv\Scripts\python.exe -m ruano.helper progress
.venv\Scripts\python.exe -m ruano.analysis runs\study\trials.csv
if exist runs\study\analysis.md start "" notepad runs\study\analysis.md
pause
