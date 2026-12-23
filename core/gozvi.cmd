@echo off
rem GozVI CLI shim for cmd.exe / PowerShell from this folder.
rem Usage:  gozvi.cmd detect --json
setlocal
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONPATH=%~dp0;%PYTHONPATH%"
python -m gozvi %*
