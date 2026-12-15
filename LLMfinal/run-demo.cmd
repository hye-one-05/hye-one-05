@echo off
setlocal
cd /d "%~dp0"
echo Preparing EYES saved-analysis demo...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1" -Demo
if errorlevel 1 (
  echo Setup failed. See the instructions in README.md.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -X utf8 "scripts\start_demo.py" %*
if errorlevel 1 (
  pause
  exit /b 1
)
endlocal
