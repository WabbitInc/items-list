@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
where py >nul 2>&1 && (set "PYTHON=py -3") || (set "PYTHON=python")
%PYTHON% -c "import PySide6" >nul 2>&1
if errorlevel 1 (
  echo Installing the Items List libraries. This happens once.
  %PYTHON% -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Could not install the libraries.
    pause
    exit /b 1
  )
)
if not exist data\items-index.tsv (
  echo Building the item files first...
  %PYTHON% convert.py
  if errorlevel 1 (
    pause
    exit /b 1
  )
)
%PYTHON% run.py
if errorlevel 1 (
  echo Items List did not stay open. See items-list-error.log if that file is here.
  pause
  exit /b 1
)
