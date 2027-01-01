@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
where py >nul 2>&1 && (set "PYTHON=py -3") || (set "PYTHON=python")
%PYTHON% convert.py
if errorlevel 1 (
  echo.
  echo The item files were not built. If Python is missing, install Python 3.11 or newer
  echo from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
  pause
  exit /b 1
)
echo.
echo Item files are in the data folder.
pause
