@echo off
setlocal
cd /d "%~dp0"
py -3.12 -c "import sys" >nul 2>&1
if not errorlevel 1 (
    py -3.12 start.py
) else (
    py -3.11 -c "import sys" >nul 2>&1
    if not errorlevel 1 (
        py -3.11 start.py
    ) else (
        python start.py
    )
)
if errorlevel 1 pause
