@echo off
rem .pyc files would record this folder's absolute path; nothing here needs them.
set PYTHONDONTWRITEBYTECODE=1
cd /d "%~dp0"
python -m unittest discover -s tests -v
