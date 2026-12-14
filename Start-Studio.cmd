@echo off
setlocal
cd /d "%~dp0"
if exist "curocx-network.exe" (
  ".\curocx-network.exe" open
) else (
  cargo run --locked --release -- open
)
if errorlevel 1 pause
