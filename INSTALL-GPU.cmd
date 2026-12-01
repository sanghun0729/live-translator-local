@echo off
setlocal
cd /d "%~dp0"
call INSTALL.cmd
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m pip install --only-binary=:all: nvidia-cublas-cu12==12.9.2.10 nvidia-cudnn-cu12==9.24.0.43 nvidia-cuda-nvrtc-cu12==12.9.86 nvidia-cuda-runtime-cu12==12.9.79
if errorlevel 1 (
    pause
    exit /b 1
)
echo GPU libraries installed. Open START.cmd and select NVIDIA GPU.
pause
