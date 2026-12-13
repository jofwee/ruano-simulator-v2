@echo off
cd /d "%~dp0"
echo Starting Egress, the replay app. Keep this window open while you use it; close it to stop.
echo It opens in your browser at http://127.0.0.1:8789/ in a few seconds.
start "" cmd /c "timeout /t 5 >nul & start http://127.0.0.1:8789/"
.venv\Scripts\python.exe viewer\app.py --port 8789
pause
