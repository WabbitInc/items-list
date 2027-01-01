@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1

REM An optional argument is a folder of saved pictures.
REM build-windows.bat
REM build-windows.bat D:\pictures
REM build-windows.bat D:\pictures --nopause
set "PICDIR="
set "NOPAUSE="
:readargs
if "%~1"=="" goto :argsdone
if /I "%~1"=="--nopause" (
  set "NOPAUSE=1"
) else if not defined PICDIR (
  set "PICDIR=%~1"
)
shift
goto :readargs
:argsdone

REM Use the Python launcher when Windows has it, otherwise python on PATH.
where py >nul 2>&1 && (set "PYLAUNCH=py -3") || (set "PYLAUNCH=python")

%PYLAUNCH% -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
if errorlevel 1 (
  echo Python 3.11 or newer is required.
  echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
  goto :endfail
)

set "VENV_PY=%~dp0.venv\Scripts\python.exe"
if not exist "%VENV_PY%" (
  echo Creating a private Python folder: .venv
  %PYLAUNCH% -m venv "%~dp0.venv"
  if errorlevel 1 (
    echo Could not create .venv.
    echo Reinstall Python 3.11 or newer from python.org and tick "Add python.exe to PATH".
    goto :endfail
  )
)

if not exist "%VENV_PY%" (
  echo The private Python folder is missing %VENV_PY%
  goto :endfail
)

echo Installing the Items List libraries into .venv ...
"%VENV_PY%" -m pip install --upgrade pip
if errorlevel 1 goto :endfail
"%VENV_PY%" -m pip install -r "%~dp0requirements.txt" pyinstaller
if errorlevel 1 goto :endfail

if not defined PICDIR (
  if defined PICTURES (
    set "PICDIR=%PICTURES%"
  ) else (
    set "PICDIR=%~dp0sample-thumbs"
  )
)

if exist "%~dp0sources\VL-ITEM-TREE.tsv" (
  echo Building the item files...
  "%VENV_PY%" "%~dp0convert.py" --pictures "%PICDIR%"
  if errorlevel 1 goto :endfail
) else (
  echo No source catalog in this copy. The program will start with 0 items.
)

echo Building ItemsList.exe ...
"%VENV_PY%" -m PyInstaller --noconfirm --distpath "%~dp0dist" --workpath "%~dp0build" "%~dp0items-list.spec"
if errorlevel 1 goto :endfail

if not exist "%~dp0dist\ItemsList\ItemsList.exe" (
  echo The build finished without dist\ItemsList\ItemsList.exe
  goto :endfail
)

if exist "%~dp0dist\ItemsList\data" rmdir /s /q "%~dp0dist\ItemsList\data"
if exist "%~dp0data" xcopy /E /I /Y "%~dp0data" "%~dp0dist\ItemsList\data" >nul
copy /Y "%~dp0README.md" "%~dp0dist\ItemsList\README.txt" >nul
copy /Y "%~dp0make-shortcut.ps1" "%~dp0dist\ItemsList\make-shortcut.ps1" >nul

echo.
echo Done. Start the program with:
echo   dist\ItemsList\ItemsList.exe
echo.
echo To put an Items List shortcut on your Desktop, run:
echo   powershell -ExecutionPolicy Bypass -File make-shortcut.ps1
echo.
echo You can zip the dist\ItemsList folder and copy it to another Windows PC.
goto :end

:endfail
echo.
echo The build did not finish. Read the messages above.
if defined NOPAUSE exit /b 1
pause
exit /b 1

:end
if defined NOPAUSE exit /b 0
pause
exit /b 0
