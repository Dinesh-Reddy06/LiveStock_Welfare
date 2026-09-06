@echo off
cd /d "%~dp0"
echo Starting frontend (vite dev server) from %cd% ...
call npm run dev
echo.
echo Frontend process exited. Press any key to close this window.
pause >nul
