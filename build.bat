@echo off
cd /d "%~dp0"
.venv\Scripts\python -m PyInstaller --noconfirm --clean --windowed --onedir --name MediaExtractorStudio --collect-all yt_dlp app.py
if errorlevel 1 exit /b 1
echo Build located in dist\MediaExtractorStudio
pause
