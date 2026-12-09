@echo off
setlocal
cd /d "%~dp0"
title FacTrail - Evidence Research Assistant

where py >nul 2>nul
if errorlevel 1 (
    echo Python Launcher was not found. Install Python 3.11 or newer and try again.
    pause
    exit /b 1
)

if not exist ".env" (
    copy ".env.example" ".env" >nul
    echo A local .env file has been created.
    echo Paste your Gemini API key into GEMINI_API_KEY, save the file, and close Notepad.
    notepad ".env"
)

if not exist ".venv\Scripts\python.exe" (
    echo Creating the Python virtual environment...
    py -3 -m venv .venv
    if errorlevel 1 goto :error
)

if not exist ".venv\factrail-dependencies-installed" (
    echo Installing Python dependencies. This step needs an internet connection.
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto :error
    type nul > ".venv\factrail-dependencies-installed"
)

echo Starting FacTrail on this computer...
".venv\Scripts\python.exe" -m streamlit run app.py --server.address 127.0.0.1 --browser.gatherUsageStats false
if errorlevel 1 goto :error
goto :eof

:error
echo FacTrail could not start. Check the Python installation, internet connection, and local .env file.
pause
exit /b 1
