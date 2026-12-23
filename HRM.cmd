@echo off
setlocal
if not exist "%~dp0.venv\Scripts\pythonw.exe" (
  echo Run scripts\install.ps1 before opening HRM.
  pause
  exit /b 1
)
start "" "%~dp0.venv\Scripts\pythonw.exe" -I -m holmes_research_mcp gui
