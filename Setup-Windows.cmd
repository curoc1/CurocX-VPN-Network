@echo off
setlocal
cd /d "%~dp0"
where npm.cmd >nul 2>nul || goto :missing
if not exist ".venv\Scripts\python.exe" (
  py -3.11 -m venv .venv || goto :missing
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :fail
set "STUDIO_PYTHON=%CD%\.venv\Scripts\python.exe"
call npm.cmd ci --ignore-scripts --no-audit --no-fund || goto :fail
call npm.cmd run build || goto :fail
call Start-Studio.cmd
exit /b %errorlevel%
:missing
echo Install Python 3.11 with the Python launcher and Node.js 22, then reopen this file.
:fail
echo Setup did not finish. Check the message above.
pause
exit /b 1
