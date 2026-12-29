@echo off
cd /d "%~dp0"
py -3 StartMenuManager.py
if errorlevel 1 (
  echo.
  echo Could not start Start Menu Repair. Make sure Python 3 is installed.
  pause
)
