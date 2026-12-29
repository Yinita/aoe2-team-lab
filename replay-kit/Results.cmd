@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONDONTWRITEBYTECODE=1
where py >nul 2>nul
if errorlevel 1 (
 python results.py "%USERPROFILE%\AoE2-private"
) else (
 py -3 results.py "%USERPROFILE%\AoE2-private"
)
pause
