@echo off
cd /d "%~dp0..\servidor"
title ConnectFood
start "" cmd /c "timeout /t 4 >nul & start http://127.0.0.1:8000"
python main.py
pause
