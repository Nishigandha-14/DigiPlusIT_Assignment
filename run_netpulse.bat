@echo off
setlocal
cd /d "%~dp0"
echo ==========================================
echo          NETPULSE NOC - NOC-5149
echo ==========================================
where py >nul 2>nul
if errorlevel 1 (
  echo Python launcher "py" was not found. Install Python 3.10 or newer and try again.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  py -m venv .venv
  if errorlevel 1 goto failed
)
echo Installing or checking dependencies...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo.
echo Processing telemetry data. This may take a few minutes...
".venv\Scripts\python.exe" app.py --process --workers 4
if errorlevel 1 goto failed
".venv\Scripts\python.exe" apply_late.py
if errorlevel 1 goto failed
echo.
echo Starting NetPulse. Open http://127.0.0.1:5000
echo Keep this window open. Press Ctrl+C to stop the server.
".venv\Scripts\python.exe" app.py
goto end
:failed
echo.
echo NetPulse could not start. Review the error above.
pause
exit /b 1
:end
endlocal
