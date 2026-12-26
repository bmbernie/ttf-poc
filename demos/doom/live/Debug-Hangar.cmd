@echo off
setlocal
set "PYTHONPATH=%~dp0..\..\..;%PYTHONPATH%"
"%~dp0..\..\..\.venv\Scripts\python.exe" -m demos.doom.live.debug_live
if %errorlevel% neq 0 pause
