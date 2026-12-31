@echo off
setlocal
cd /d "%~dp0"
python -B -X utf8 -m novel_agent.api_check
if errorlevel 1 pause
