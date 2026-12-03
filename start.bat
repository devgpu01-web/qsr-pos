@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Setting up for first run...
  py -3 -m venv .venv
  .venv\Scripts\python -m pip install -q -r requirements.txt
)
.venv\Scripts\python run_server.py
pause
