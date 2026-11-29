@echo off
setlocal
where node >nul 2>nul
if errorlevel 1 (
  echo Node.js nao encontrado. Instale a versao LTS em https://nodejs.org e rode de novo.
  pause
  exit /b 1
)
cd /d "%~dp0..\servidor"
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm --onefile --name ConnectFood-Servidor --distpath ..\desktop\servidor-bundle --workpath ..\build\servidor --specpath ..\build --collect-submodules uvicorn --hidden-import multipart --add-data "%CD%\index.html;." --add-data "%CD%\sw.js;." --add-data "%CD%\manifest.webmanifest;." --add-data "%CD%\icon.svg;." --add-data "%CD%\icon-192.png;." --add-data "%CD%\icon-512.png;." main.py
if errorlevel 1 (
  echo FALHA ao gerar o servidor.
  pause
  exit /b 1
)
cd /d "%~dp0..\desktop"
> config-padrao.json echo {"modo":"local","url":""}
if not exist node_modules call npm install
call npm run dist:completo
if errorlevel 1 (
  echo.
  echo FALHA ao gerar o instalador. Se o erro citar symbolic link, ative o Modo de desenvolvedor do Windows ou execute como administrador.
  pause
  exit /b 1
)
echo.
echo Instalador completo gerado em dist-desktop
explorer ..\dist-desktop
pause
