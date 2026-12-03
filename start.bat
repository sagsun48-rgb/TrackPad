@echo off
cd /d "%~dp0"
title TrackPad

rem --- find Python (py launcher first, then python; skip the Microsoft Store stub) ---
set "PY="
set "PYW="
py -3 -c "import sys" >nul 2>nul
if not errorlevel 1 (set "PY=py -3" & set "PYW=pyw -3")
if defined PY goto havepy
python -c "import sys" >nul 2>nul
if not errorlevel 1 (set "PY=python" & set "PYW=pythonw")
if defined PY goto havepy
goto nopython

:havepy
%PY% -c "import sys; sys.exit(0 if sys.version_info[:2] >= (3,10) else 1)" >nul 2>nul
if errorlevel 1 goto badversion

echo Closing the TrackPad that is already running, if any...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and $_.CommandLine -like '*TrackPad*' -and ($_.CommandLine -like '*main.py*' -or $_.CommandLine -like '*overlay.py*') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>nul
echo Checking TrackPad components...
echo The first start downloads about 90 MB, please wait.
%PY% -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto err

rem start without a console window when possible
%PYW% -c "pass" >nul 2>nul
if errorlevel 1 goto withconsole
start "" %PYW% "%~dp0main.py"
exit /b 0
:withconsole
start "" %PY% "%~dp0main.py"
exit /b 0

:nopython
echo.
echo Python is not installed on this PC. TrackPad needs it.
where winget >nul 2>nul
if errorlevel 1 goto manual
echo Installing Python 3.12 automatically, this takes a minute...
winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
if errorlevel 1 goto manual
echo.
echo Python is installed. Close this window and run start.bat again.
pause
exit /b 0
:manual
echo.
echo Please install Python 3.12 from the page that opens now.
echo IMPORTANT: on the first screen of the installer tick "Add python.exe to PATH".
echo Then run start.bat again.
start "" "https://www.python.org/downloads/windows/"
pause
exit /b 1

:badversion
echo.
echo Your Python is too old. TrackPad needs Python 3.10 or newer, 3.12 is recommended.
echo Install Python 3.12 from https://www.python.org/downloads/windows/ and run start.bat again.
start "" "https://www.python.org/downloads/windows/"
pause
exit /b 1

:err
echo.
echo Could not install the components. Check the internet connection and run start.bat again.
echo If it keeps failing, install Python 3.12 from python.org and try again.
echo Or send the text above to the developer.
pause
exit /b 1
