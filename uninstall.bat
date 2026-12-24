@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto missing
".venv\Scripts\python.exe" desktop_pet.py --uninstall
echo To close Mochi now, right-click it and choose Quit.
echo You can then delete this folder.
pause
exit /b 0

:missing
echo Mochi was not installed from this folder.
pause
