@echo off
net session >nul 2>nul
if errorlevel 1 (
  echo Execute como administrador: botao direito neste arquivo e "Executar como administrador".
  pause
  exit /b 1
)
netsh advfirewall firewall add rule name="ConnectFood 8000" dir=in action=allow protocol=TCP localport=8000
echo Porta 8000 liberada no Firewall do Windows.
pause
