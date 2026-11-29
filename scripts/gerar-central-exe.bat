@echo off
setlocal
cd /d "%~dp0..\central"
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm --onefile --noconsole --name ConnectFood-Central --distpath ..\dist-central --workpath ..\build\central --specpath ..\build --collect-submodules uvicorn --hidden-import multipart --add-data "%CD%\central.html;." central_app.py
if errorlevel 1 (
  echo.
  echo FALHA ao gerar o Central.
  pause
  exit /b 1
)
echo.
echo Central gerado em dist-central\ConnectFood-Central.exe
explorer ..\dist-central
pause
