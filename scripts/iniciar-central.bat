@echo off
cd /d "%~dp0..\central"
python -m pip install -r requirements.txt
set /p CENTRAL_SENHA=Defina a senha do painel central: 
start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:9000"
python -m uvicorn central:app --port 9000
pause
