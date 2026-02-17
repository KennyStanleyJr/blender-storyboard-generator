@echo off
REM Create a venv and install AI dependencies. Then set "Python for AI images"
REM in Blender addon preferences to the path printed at the end.
setlocal
cd /d "%~dp0"

if not exist ".venv" (
    echo Creating virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo Failed to create venv. Make sure 'python' is on your PATH.
        exit /b 1
    )
)

echo Installing torch, diffusers, etc. (this may take several minutes)...
call .venv\Scripts\activate.bat
pip install -r requirements-external.txt
if errorlevel 1 (
    echo pip install failed.
    exit /b 1
)

set PY_PATH=%CD%\.venv\Scripts\python.exe
echo.
echo Done. In Blender:
echo   1. Edit -^> Preferences -^> Add-ons -^> Storyboard from Text
echo   2. Set "Python for AI images" to:
echo.
echo   %PY_PATH%
echo.
pause
