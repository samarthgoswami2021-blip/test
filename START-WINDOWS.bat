@echo off
cd /d "%~dp0"
if not exist main.py goto fail
if not exist requirements-sheets.txt goto fail
if not exist .venv\Scripts\python.exe python -m venv .venv
if errorlevel 1 goto fail
.venv\Scripts\python.exe -m pip install -r requirements-sheets.txt
if errorlevel 1 goto fail
if not defined CREATORVAULT_GOOGLE_CREDENTIALS (
  echo Google sync is optional. Enter the full JSON key path without quotes or press Enter to skip.
  set /p CREATORVAULT_GOOGLE_CREDENTIALS=Credentials path: 
)
.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --workers 1
pause
exit /b
:fail
echo Setup failed. Extract the complete ZIP, install Python 3.11 or 3.12 and try again.
pause
exit /b 1
