@echo off
setlocal
cd /d "%~dp0"
if not exist "dist-global\index.html" goto :missing
if not exist ".venv\Scripts\python.exe" goto :missing
".venv\Scripts\python.exe" -B studio_window.py
if errorlevel 1 pause
exit /b
:missing
echo Run Setup-Windows.cmd first.
pause
exit /b 1
