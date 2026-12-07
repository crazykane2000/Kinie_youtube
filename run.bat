@echo off
cd /d "%~dp0"
if exist ".runtime\node_modules\deno\deno.exe" set "PATH=%~dp0.runtime\node_modules\deno;%PATH%"
.venv\Scripts\python app.py
pause
