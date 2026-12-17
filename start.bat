@echo off
rem Peekaboo - one-click start for Windows: installs what is missing, then runs the app.
cd /d "%~dp0"
where python >nul 2>nul || (
  echo Python is not installed. Get it from https://www.python.org/downloads/ ^(tick "Add to PATH"^).
  echo Python kurulu degil. https://www.python.org/downloads/ adresinden kur ^("Add to PATH" sec^).
  pause
  exit /b 1
)
python -c "import cv2, serial, PySide6, numpy" 2>nul || python -m pip install -r requirements.txt || (
  pause
  exit /b 1
)
python run.py
if errorlevel 1 pause
