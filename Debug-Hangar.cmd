@echo off
setlocal
"%~dp0.venv\Scripts\python.exe" "%~dp0debug_live.py"
if errorlevel 1 pause
