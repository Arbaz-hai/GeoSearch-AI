@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Create the Python environment using the instructions in README.md.
  exit /b 1
)
call npm.cmd --prefix frontend run build
if errorlevel 1 exit /b 1
where.exe ollama >nul 2>nul && ollama list >nul
".venv\Scripts\python.exe" run_server.py
