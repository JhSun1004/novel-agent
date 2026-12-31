@echo off
setlocal
cd /d "%~dp0"
python -B -m novel_agent.launcher
if errorlevel 1 pause
