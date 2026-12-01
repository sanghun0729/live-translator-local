@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\local-ready" (
    call INSTALL.cmd
    if errorlevel 1 exit /b 1
)
".venv\Scripts\python.exe" app.py
if errorlevel 1 pause
