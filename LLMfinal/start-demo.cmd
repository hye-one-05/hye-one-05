@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run setup.ps1 first to prepare the project environment.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -X utf8 "scripts\start_demo.py"
if errorlevel 1 pause
