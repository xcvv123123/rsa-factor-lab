@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel% equ 0 (
    py -3 server.py --open
) else (
    python server.py --open
)
if errorlevel 1 (
    echo.
    echo Startup failed. Install Python 3.10+ or try: python server.py --port 8766 --open
    pause
)
endlocal
