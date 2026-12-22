@echo off
rem Builds dist\WorldBackdrop.exe (single file). Run from the project folder.
cd /d "%~dp0"

python -m pip install --upgrade pyinstaller pystray pillow numpy
if errorlevel 1 goto :fail

if not exist worldbackdrop.ico python make_icon.py
if errorlevel 1 goto :fail

python -m PyInstaller --noconfirm --clean WorldBackdrop.spec
if errorlevel 1 goto :fail

echo.
echo Done: dist\WorldBackdrop.exe
pause
exit /b 0

:fail
echo.
echo Build failed - see the messages above.
pause
exit /b 1
