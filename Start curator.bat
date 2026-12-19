@echo off
title The Curator
cd /d "%~dp0"
set PY=
if exist "%~dp0runtime\python.exe" set PY="%~dp0runtime\python.exe"
if not defined PY (where py >nul 2>nul && set PY=py)
if not defined PY (where python >nul 2>nul && set PY=python)
if not defined PY (
  echo Python wasn't found on this PC. Install it from python.org ^(tick "Add python.exe to PATH"^), then run this again.
  pause
  exit /b
)
:run
%PY% server.py
rem Exit code 3 means the curator updated itself: start it again straight away.
if %errorlevel%==3 (
  set CURATOR_RESTARTED=1
  goto run
)
pause
