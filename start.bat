@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" goto missing
start "" ".venv\Scripts\pythonw.exe" "%~dp0desktop_pet.py"
exit /b 0

:missing
echo Please run install.bat first.
pause
