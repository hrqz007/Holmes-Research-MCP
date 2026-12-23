@echo off
setlocal
set "HRM_UV=uv.exe"
if exist "%USERPROFILE%\.local\bin\uv.exe" set "HRM_UV=%USERPROFILE%\.local\bin\uv.exe"
"%HRM_UV%" run --isolated --no-project --managed-python --python 3.12 python -I "%~dp0scripts\windows.py" install
if errorlevel 1 (
  echo HRM install failed. Check uv and the messages above.
  if /i not "%~1"=="/quiet" pause
  exit /b 1
)
if /i "%~1"=="/quiet" exit /b 0
call "%~dp0HRM.cmd"
