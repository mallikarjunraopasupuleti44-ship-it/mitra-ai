@echo off
cd /d "%~dp0"
if exist "dist\MITRA\MITRA.exe" (
    start "" "dist\MITRA\MITRA.exe" %*
    exit /b 0
)
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" desktop_shell.py %*
    exit /b 0
)
start "" pythonw desktop_shell.py %*
