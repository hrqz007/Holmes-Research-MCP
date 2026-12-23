@echo off
setlocal
set "HRM_UV=uv.exe"
if exist "%USERPROFILE%\.local\bin\uv.exe" set "HRM_UV=%USERPROFILE%\.local\bin\uv.exe"
"%HRM_UV%" run --isolated --no-project --managed-python --python 3.12 python -I "%~dp0scripts\setup_pc.py" %*
exit /b %errorlevel%
