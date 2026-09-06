@echo off
cd /d "%~dp0"
echo Starting backend (uvicorn) from %cd% ...
".venv\Scripts\uvicorn.exe" app.main:app --reload --host 127.0.0.1 --port 8000
echo.
echo Backend process exited. Press any key to close this window.
pause >nul
