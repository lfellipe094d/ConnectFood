@echo off
cd /d "%~dp0..\servidor"
where python >nul 2>nul
if errorlevel 1 (
  echo Python nao encontrado. Instale em https://www.python.org/downloads/ marcando "Add python.exe to PATH".
  pause
  exit /b 1
)
python -m pip install -r requirements.txt
echo.
echo Pronto. Para iniciar: scripts\iniciar.bat
pause
