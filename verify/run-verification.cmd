@echo off
rem GozVI verification - one double-click.
rem The logic is in run-verification.ps1 next to this file; this only keeps the window open.
setlocal
title GozVI verification
rem Python must not write .pyc files into this folder: they carry absolute paths.
set PYTHONDONTWRITEBYTECODE=1
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run-verification.ps1" %*
set "rc=%errorlevel%"
echo.
pause
exit /b %rc%
