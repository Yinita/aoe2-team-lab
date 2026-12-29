@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONDONTWRITEBYTECODE=1
set "python=py -3"
where py >nul 2>nul
if errorlevel 1 set "python=python"
%python% -c "import sys; assert sys.version_info >= (3,10)" >nul 2>nul
if errorlevel 1 (
 echo Python 3.10 or newer is required. See README.md.
 goto done
)
%python% prepare.py "yo-xuanlv-4v4.zip"
if errorlevel 1 goto done
%python% -c "import mgz" >nul 2>nul
if not errorlevel 1 %python% analyze.py
echo Pilot 493892817. The replay needs build 180059.
echo See README.md and WINDOWS_HANDOFF.md. No files are sent.
explorer "%USERPROFILE%\AoE2-private"
:done
pause
