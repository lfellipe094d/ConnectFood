@echo off
setlocal
cd /d "%~dp0..\desktop"
where node >nul 2>nul
if errorlevel 1 (
  echo Node.js nao encontrado. Instale a versao LTS em https://nodejs.org e rode de novo.
  pause
  exit /b 1
)
rem Uso: gerar-instalador-cliente.bat https://empresa.onrender.com   ^(o endereco fica pre-configurado^)
set URL=%~1
> config-padrao.json echo {"modo":"remoto","url":"%URL%"}
if not exist node_modules call npm install
call npm run dist:cliente
if errorlevel 1 (
  echo.
  echo FALHA ao gerar o instalador. Se o erro citar symbolic link, ative o Modo de desenvolvedor do Windows ou execute como administrador.
  pause
  exit /b 1
)
echo.
echo Instalador gerado em dist-desktop
explorer ..\dist-desktop
pause
