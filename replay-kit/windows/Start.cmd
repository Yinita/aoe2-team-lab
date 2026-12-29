@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
where py >nul 2>&1
if not errorlevel 1 (
  py -3 -B main.py
) else (
  python -B main.py
)
if errorlevel 1 echo Check Python 3.10+ and your local 67-game package.
pause
