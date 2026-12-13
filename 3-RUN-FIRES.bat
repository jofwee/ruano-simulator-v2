@echo off
cd /d "%~dp0"
powershell -ExecutionPolicy Bypass -File tools\run_all_fires.ps1
pause
