@echo off
rem setup.bat - Happiness Sharing AI Matching Service
rem This file must stay ASCII-only with CRLF line endings. All logic lives in scripts\setup.ps1 (UTF-8).
setlocal
cd /d "%~dp0"
if not exist "%~dp0scripts\setup.ps1" (
  echo [ERROR] scripts\setup.ps1 was not found.
  echo         Please extract the WHOLE zip file first ^(right-click the zip, "Extract All"^),
  echo         then run setup.bat from the extracted folder.
  pause
  exit /b 1
)
set "PS_EXE=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if not exist "%PS_EXE%" set "PS_EXE=powershell.exe"
"%PS_EXE%" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup.ps1" %*
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%