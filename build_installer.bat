@echo off
cd /d "%~dp0"
call build.bat
if errorlevel 1 exit /b 1
set "CATPOPS_ISCC="
if exist "%~dp0.runtime\inno\compiler\ISCC.exe" set "CATPOPS_ISCC=%~dp0.runtime\inno\compiler\ISCC.exe"
for /f "delims=" %%I in ('where ISCC.exe 2^>nul') do if not defined CATPOPS_ISCC set "CATPOPS_ISCC=%%I"
if not defined CATPOPS_ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "CATPOPS_ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not defined CATPOPS_ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "CATPOPS_ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined CATPOPS_ISCC (
    echo Install Inno Setup 6 to compile the installer.
    exit /b 1
)
"%CATPOPS_ISCC%" "installer\CatpopsMediaStudio.iss"
exit /b %errorlevel%
