@echo off
cd /d "%~dp0"
python -c "import numpy, tkinter" 2>nul
if errorlevel 1 (
 echo Check Python, Tk and NumPy. See README.md
 pause
 exit /b 1
)
start "" pythonw "connect.py"
