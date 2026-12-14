@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
    if errorlevel 1 goto failed
    .venv\Scripts\python.exe -m pip install -r requirements.txt
    if errorlevel 1 goto failed
    .venv\Scripts\python.exe -m playwright install chromium
    if errorlevel 1 goto failed
)
.venv\Scripts\python.exe -X utf8 launch.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo Kayan could not start. Check Python and data\server.log.
pause
