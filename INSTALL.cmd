@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -3.12 -m venv .venv
    if errorlevel 1 goto :fail
)
".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements.txt
if errorlevel 1 goto :fail
type nul > ".venv\local-ready"
exit /b 0
:fail
echo Install Python 3.12 x64 with the py launcher, then retry.
pause
exit /b 1
