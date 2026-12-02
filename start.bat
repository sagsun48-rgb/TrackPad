@echo off
cd /d "%~dp0"
title TrackPad
echo Closing the TrackPad that is already running (if any)...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and $_.CommandLine -like '*TrackPad*' -and ($_.CommandLine -like '*main.py*' -or $_.CommandLine -like '*overlay.py*') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>nul
echo Checking TrackPad components...
echo (the first start downloads about 90 MB, please wait)
py -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto err
where pyw >nul 2>nul
if errorlevel 1 (start "" py "%~dp0main.py") else (start "" pyw "%~dp0main.py")
exit /b 0
:err
echo.
echo Could not install the components. Check the internet connection and run start.bat again.
pause
