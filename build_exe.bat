@echo off
cd /d "%~dp0"
title Build TrackPad.exe
set "PY="
py -3 -c "import sys" >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if defined PY goto go
python -c "import sys" >nul 2>nul
if not errorlevel 1 set "PY=python"
if not defined PY (
  echo Python is not installed. Install Python 3.12 from python.org and try again.
  pause
  exit /b 1
)
:go
%PY% -m pip install --disable-pip-version-check -q -r requirements.txt pyinstaller
if errorlevel 1 (
  echo Could not install the build tools.
  pause
  exit /b 1
)
%PY% build_exe.py
if errorlevel 1 (
  echo Build failed.
  pause
  exit /b 1
)
echo.
echo Done. The app is in dist\TrackPad\TrackPad.exe
pause
