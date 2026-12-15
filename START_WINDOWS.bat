@echo off
setlocal
cd /d "%~dp0"
title MLBattles Setup

where py >nul 2>nul
if %ERRORLEVEL%==0 set "PY=py -3"
if not defined PY set "PY=python"

%PY% --version >nul 2>&1
if %ERRORLEVEL% neq 0 goto :nopython

if not exist venv\Scripts\python.exe (
    echo Creating virtual environment in venv\ ...
    %PY% -m venv venv
    if %ERRORLEVEL% neq 0 goto :fail
)
set "VPY=venv\Scripts\python.exe"

if not exist .env (
    copy .env.example .env >nul
    echo Created .env from .env.example - only needed for the Twitch bot / donations.
    echo The dashboard and arena demo work without it.
)

echo Installing/updating dependencies - first run downloads PyTorch etc and can take a few minutes...
%VPY% -m pip install --upgrade pip
%VPY% -m pip install -r requirements.txt
if %ERRORLEVEL% neq 0 goto :fail

:menu
echo.
echo === MLBattles ===
echo [1] Fighter Creator dashboard (browser)
echo [2] Arena demo (no Twitch needed)
echo [3] Twitch bot + arena (needs .env filled in)
echo [4] Exit
choice /C 1234 /M "Choose"
if %ERRORLEVEL%==4 goto :done
if %ERRORLEVEL%==3 goto :bot
if %ERRORLEVEL%==2 goto :demo
if %ERRORLEVEL%==1 goto :dash
goto :done

:dash
start "" http://localhost:8000/dashboard
%VPY% -m uvicorn server:app --host 127.0.0.1 --port 8000
goto :menu

:demo
%VPY% simulate_match.py --demo
goto :menu

:bot
findstr /C:"REPLACE_ME" .env >nul 2>&1
if %ERRORLEVEL%==0 (
    echo .env still has REPLACE_ME placeholders - edit it with your Twitch credentials first.
    pause
    goto :menu
)
%VPY% bot.py
goto :menu

:nopython
echo Python 3.11 or newer was not found.
echo Install it from https://www.python.org/downloads/ - tick "Add python.exe to PATH" during setup.
pause
exit /b 1

:fail
echo.
echo Setup failed - see the messages above. Common fixes: internet connection for the first install,
echo Python 3.11+ installed, or enough disk space for PyTorch.
pause
exit /b 1

:done
exit /b 0
