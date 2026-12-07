@echo off
cd /d "%~dp0"
.venv\Scripts\python -m PyInstaller --noconfirm --clean CatpopsMediaStudio.spec
if errorlevel 1 exit /b 1
echo Build located in dist\CatpopsMediaStudio
