@echo off
setlocal
cd /d "%~dp0"
if not exist "bin\curocx-network.exe" goto source
echo.
echo    CUROCX   /   NETWORK STUDIO     1.3
echo.
echo    [1] Hemen basla    Harita ve ag takibi
echo    [2] Tum araclar    Ilk kurulum internet gerektirir
echo    [3] Onar           Masaustu paketlerini yeniden kur
echo    [4] Cikis
echo.
choice /C 1234 /N /M "Seciminiz (1-4) "
if errorlevel 4 exit /b
if errorlevel 3 goto repair
if errorlevel 2 goto desktop
call Hizli-Baslat.cmd
exit /b
:desktop
call Tum-Araclar.cmd
exit /b
:repair
"bin\curocx-network.exe" repair
if errorlevel 1 pause
exit /b
:source
if not exist "dist-global\index.html" goto :missing
if not exist ".venv\Scripts\python.exe" goto :missing
".venv\Scripts\python.exe" -B studio_window.py
if errorlevel 1 pause
exit /b
:missing
echo Run Setup-Windows.cmd first.
pause
exit /b 1
