@echo off
title JK Tyre Thickness Monitor
echo Installing dependencies...
python -m pip install -r requirements.txt --quiet
echo Starting server...
echo.
echo Dashboard: http://localhost:5000
echo Press Ctrl+C to stop.
echo.
python app.py
pause
