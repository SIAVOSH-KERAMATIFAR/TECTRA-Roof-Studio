@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0installer\Deploy.ps1" -Mode rollback
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" echo Deployment stopped. Read the message above before reloading pyRevit.
pause
exit /b %RESULT%
