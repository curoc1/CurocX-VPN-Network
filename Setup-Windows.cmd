@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.11 -m venv .venv || goto :fail
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :fail
".venv\Scripts\python.exe" -B prepare_windows.py || goto :fail
call Start-Studio.cmd
exit /b %errorlevel%
:fail
echo Install Python 3.11 with the Windows Python launcher and try again.
pause
exit /b 1
