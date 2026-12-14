@echo off
setlocal
cd /d "%~dp0"
if exist "bin\curocx-network.exe" (
  "bin\curocx-network.exe" open
) else (
  cargo run --release --locked -- open
)
if errorlevel 1 pause
