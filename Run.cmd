@echo off
cd /d "%~dp0"
set PYTHONDONTWRITEBYTECODE=1
if not exist .venv\Scripts\python.exe (echo Prepare the offline environment first. & exit /b 1)
.venv\Scripts\python.exe -B private_apfs.py
pause
