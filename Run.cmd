@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "PYTHONPATH="
where node >nul 2>nul || (echo Install Node.js LTS and reopen Run.cmd. & goto fail)
if exist ".venv\Scripts\python.exe" if exist ".venv\installed" goto run
where uv >nul 2>nul && goto useuv
where py >nul 2>nul || (echo Install Python 3.12 x64 with Python Launcher or install uv. & goto fail)
if not exist ".venv\Scripts\python.exe" py -3.12 -m venv .venv
if not exist ".venv\Scripts\python.exe" goto fail
".venv\Scripts\python.exe" -m pip install --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.txt || goto fail
goto done
:useuv
if not exist ".venv\Scripts\python.exe" uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe --index https://download.pytorch.org/whl/cpu --index-strategy unsafe-best-match -r requirements.txt || goto fail
:done
echo ready>.venv\installed
:run
".venv\Scripts\python.exe" -B server.py %*
if errorlevel 1 goto fail
exit /b 0
:fail
echo Setup or start failed. See README.md.
pause
exit /b 1
