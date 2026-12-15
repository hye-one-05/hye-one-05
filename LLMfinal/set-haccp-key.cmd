@echo off
powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\set_haccp_key.ps1"
if errorlevel 1 echo Key setup failed. No key value is displayed.
pause
