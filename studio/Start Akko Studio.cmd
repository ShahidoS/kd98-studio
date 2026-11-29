@echo off
setlocal
cd /d "%~dp0"
where python.exe >nul 2>nul
if errorlevel 1 (
    py.exe -3 "%~dp0studio.py" %*
) else (
    python.exe "%~dp0studio.py" %*
)
if errorlevel 1 pause
