@echo off
setlocal
"%~dp0.venv\Scripts\python.exe" "%~dp0doom.py" %*
if %errorlevel% neq 0 pause
