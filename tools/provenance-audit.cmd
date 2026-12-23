@echo off
setlocal
cd /d "%~dp0.."
python tools\provenance_audit.py %*
set "rc=%ERRORLEVEL%"
echo.
echo PROVENANCE AUDIT EXIT CODE: %rc%
exit /b %rc%
