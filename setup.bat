@echo off
cd /d "%~dp0"
python -m venv .venv || goto fail
.venv\Scripts\python -m pip install -U pip || goto fail
.venv\Scripts\python -m pip install -U -r requirements.txt || goto fail
where ffmpeg >nul 2>&1 || winget install --id Gyan.FFmpeg -e
where deno >nul 2>&1 || winget install --id DenoLand.Deno -e
echo Setup complete. Reopen terminal to refresh PATH.
pause
exit /b 0
:fail
echo Setup failed. Install Python 3.11 or 3.12 and try again.
pause
exit /b 1
