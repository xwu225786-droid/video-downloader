@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0VoxPull\scripts\create-desktop-shortcut.ps1"
set "result=%errorlevel%"
if not "%result%"=="0" echo Shortcut creation failed. See the message above.
pause
exit /b %result%
