@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto setup
if exist "frontend\dist\index.html" goto launch
:setup
where py >nul 2>nul
if errorlevel 1 (
  python setup_local.py
) else (
  py -3.11 setup_local.py
)
if errorlevel 1 goto failed
:launch
".venv\Scripts\python.exe" run.py --open
if not errorlevel 1 exit /b 0
:failed
echo See docs\SETUP.md for troubleshooting.
pause
exit /b 1
