@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" server.py --transport streamable-http
pause
