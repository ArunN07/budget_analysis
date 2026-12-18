@echo off
cd /d "%~dp0"
uv run budget-app %*
pause
