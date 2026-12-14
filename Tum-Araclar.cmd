@echo off
setlocal
cd /d "%~dp0"
if not exist "bin\curocx-network.exe" goto source
"bin\curocx-network.exe" desktop
if not errorlevel 1 exit /b 0
echo.
echo Tam kurulum tamamlanamadi. Ag baglantinizi ve bos alani kontrol edin.
echo Hizli surum icin Start-Studio.cmd dosyasini acabilirsiniz.
pause
exit /b 1
:source
call Setup-Windows.cmd
