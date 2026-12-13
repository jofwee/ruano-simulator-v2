@echo off
cd /d "%~dp0"
powershell -ExecutionPolicy Bypass -File tools\run_study.ps1
pause
