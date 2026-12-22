@echo off
cd /d "%~dp0"
echo Looking for the newest answers CSV in your Downloads folder...
python -m aivis import --latest --open
echo.
pause
