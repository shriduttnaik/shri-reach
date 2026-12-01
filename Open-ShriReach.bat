@echo off
rem Shri Reach: starts the app (if it is not running yet) and opens it in its own window.
cd /d "%~dp0"
powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing http://127.0.0.1:7894/api/status -TimeoutSec 5 | Out-Null; exit 0 } catch { exit 1 }"
if not errorlevel 1 goto open

rem Find Python 3.10 or newer: pythonw on PATH first, else the py launcher.
set "PYW="
set "PY="
for /f "delims=" %%i in ('where pythonw 2^>nul') do if not defined PYW set "PYW=%%i"
if defined PYW set "PY=%PYW:pythonw.exe=python.exe%"
if not defined PYW (
  where pyw >nul 2>nul && set "PYW=pyw" && set "PY=py"
)
if not defined PYW (
  echo Shri Reach needs Python 3.10 or newer: https://www.python.org/downloads/
  echo When installing, tick "Add python.exe to PATH". Then open Shri Reach again.
  pause
  exit /b 1
)
"%PY%" -c "import openpyxl" >nul 2>nul
if errorlevel 1 (
  echo Installing openpyxl, needed for the Excel plan ...
  "%PY%" -m pip install --user -r "%~dp0requirements.txt"
  if errorlevel 1 ( pause & exit /b 1 )
)
start "" "%PYW%" "%~dp0app.py"
powershell -NoProfile -Command "for ($i=0; $i -lt 30; $i++) { try { Invoke-WebRequest -UseBasicParsing http://127.0.0.1:7894/ -TimeoutSec 2 | Out-Null; exit 0 } catch { Start-Sleep -Milliseconds 500 } }"

:open
set "EDGE=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" set "EDGE=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"
if exist "%EDGE%" (
  start "" "%EDGE%" --app=http://127.0.0.1:7894/ --window-size=1360,900
) else (
  start "" http://127.0.0.1:7894/
)
