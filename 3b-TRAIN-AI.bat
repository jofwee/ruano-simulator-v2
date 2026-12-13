@echo off
cd /d "%~dp0"
if not exist data\fds\training\train (echo The training fires are not run yet. Run 3-RUN-FIRES.bat first. They come from .fds files in data\fds-input\training\train. & pause & exit /b 1)
if not exist data\fds\training\check (echo The check fires are not run yet. Run 3-RUN-FIRES.bat first. They come from .fds files in data\fds-input\training\check. & pause & exit /b 1)
if exist runs\checkpoints\final\checkpoint.json (echo The AI is already trained: runs\checkpoints\final. Nothing to do. & pause & exit /b 0)
echo Training the AI. This takes many hours. Keep this window open. If it stops, run this again; it continues from the last save.
powershell -ExecutionPolicy Bypass -Command ". .\tools\stay_awake.ps1; .\.venv\Scripts\python.exe -u -m ruano.dqn train --episodes 2000 --fires-dir data\fds\training --out runs\checkpoints\final"
pause
