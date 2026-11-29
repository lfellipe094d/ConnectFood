@echo off
setlocal
cd /d "%~dp0..\cliente"
python -m pip install pyinstaller
python -m PyInstaller --noconfirm --onefile --noconsole --name ConnectFood --distpath ..\dist-cliente --workpath ..\build\cliente --specpath ..\build launcher.py
if errorlevel 1 (
  echo.
  echo FALHA ao gerar o cliente.
  pause
  exit /b 1
)
echo.
echo Cliente gerado em dist-cliente.
explorer ..\dist-cliente
pause
