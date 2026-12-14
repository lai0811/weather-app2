@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv
)
".venv\Scripts\python.exe" -c "import starlette, uvicorn, ultralytics" >nul 2>&1
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 (
    pause
    exit /b 1
  )
)
echo WashWell: http://localhost:8501
echo Keep this window open. Press Ctrl+C to stop.
".venv\Scripts\python.exe" run_service.py
pause
