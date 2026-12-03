@echo off
rem Starts CV Screening by Shreshta. The first run creates a private Python
rem environment in the .venv folder and installs what the app needs.
setlocal
cd /d "%~dp0"
title CV Screening by Shreshta
if "%CV_PORT%"=="" set "CV_PORT=8000"

if exist ".venv\.installed" goto start

echo First run: setting up. This needs an internet connection and takes a few minutes.
echo.
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 goto nopython
%PY% -m venv .venv
if errorlevel 1 goto nopython
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo ok> ".venv\.installed"

:start
echo.
echo CV Screening by Shreshta is starting at http://localhost:%CV_PORT%
echo The very first start also downloads a small language model (about 70 MB).
echo Keep this window open while you use the app. Close it or press Ctrl+C to stop.
echo.
if not defined CV_NO_BROWSER start "" /min cmd /c "ping -n 6 127.0.0.1 >nul & start http://localhost:%CV_PORT%"
".venv\Scripts\python.exe" -m uvicorn app.main:app --port %CV_PORT%
if errorlevel 1 (
  echo.
  echo The app stopped with an error. If port %CV_PORT% is in use by another program,
  echo close that program, or run:  set CV_PORT=8010  and then run.bat again.
  pause
)
goto :eof

:nopython
echo.
echo Python 3.10 or newer was not found.
echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH",
echo then run this file again.
pause
exit /b 1

:failed
echo.
echo The install did not finish. Check the internet connection and run this file again.
pause
exit /b 1
