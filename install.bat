@echo off
setlocal
cd /d "%~dp0"
echo Setting up Mochi. The first time can take a few minutes.
echo.

set "PY="
py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && set "PY=python"
if not defined PY goto nopython

%PY% -m venv .venv || goto failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
".venv\Scripts\python.exe" desktop_pet.py --install || goto failed
start "" ".venv\Scripts\pythonw.exe" "%~dp0desktop_pet.py"

echo.
echo Done! Mochi is running and will start when you log in.
pause
exit /b 0

:nopython
echo Python 3.10 or newer was not found.
echo Install it from https://www.python.org/downloads/
echo Tick "Add python.exe to PATH", then run install.bat again.
pause
exit /b 1

:failed
echo.
echo Setup failed. Copy the messages above into a GitHub issue.
pause
exit /b 1
