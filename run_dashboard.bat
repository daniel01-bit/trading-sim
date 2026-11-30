@echo off
REM Double-click to open the trading-sim dashboard in your browser.
REM First run creates a local virtual environment (.venv) and installs packages (a few minutes).
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python 3.11+ is required: https://www.python.org/downloads/  ^(tick "Add python.exe to PATH"^)
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  python -m venv .venv || goto :fail
)
".venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
".venv\Scripts\python.exe" -m pip install --quiet -e ".[app]" || goto :fail
echo Opening dashboard at http://localhost:8501  (close this window to stop it)
".venv\Scripts\python.exe" -m streamlit run app\main.py --server.headless false
goto :eof
:fail
echo Setup failed. Scroll up for the error.
pause
exit /b 1
