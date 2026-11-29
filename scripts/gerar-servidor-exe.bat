@echo off
setlocal
cd /d "%~dp0..\servidor"
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm --onefile --name ConnectFood-Servidor --distpath ..\dist-servidor --workpath ..\build\servidor --specpath ..\build --collect-submodules uvicorn --hidden-import multipart --add-data "%CD%\index.html;." --add-data "%CD%\sw.js;." --add-data "%CD%\manifest.webmanifest;." --add-data "%CD%\icon.svg;." --add-data "%CD%\icon-192.png;." --add-data "%CD%\icon-512.png;." main.py
if errorlevel 1 (
  echo.
  echo FALHA ao gerar o servidor.
  pause
  exit /b 1
)
if not exist "..\dist-servidor\.env" copy "..\docs\servidor.env.exemplo" "..\dist-servidor\.env" >nul
echo.
echo Servidor gerado em dist-servidor. Edite o arquivo .env (nome da empresa) antes de entregar.
explorer ..\dist-servidor
pause
