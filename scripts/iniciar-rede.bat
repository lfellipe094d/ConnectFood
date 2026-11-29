@echo off
cd /d "%~dp0..\servidor"
title ConnectFood (rede interna)
set HOST=0.0.0.0
python main.py
pause
