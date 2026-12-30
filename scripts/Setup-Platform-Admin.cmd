@echo off
setlocal
cd /d "%~dp0.."
".venv\Scripts\python.exe" -m app.scripts.platform_admin --setup-window
if errorlevel 1 pause
