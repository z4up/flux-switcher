@echo off
cd /d "%~dp0"

if not exist assets\icon.ico goto missing_assets
if not exist assets\icon-256.png goto missing_assets

python -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto failed

python -m PyInstaller --noconfirm --onedir --windowed --name flux --icon assets\icon.ico --add-data "assets;assets" flux.py
if errorlevel 1 goto failed
if not exist dist\flux\flux.exe goto failed

powershell -NoProfile -Command "Compress-Archive -Path 'dist\flux' -DestinationPath 'dist\flux-windows.zip' -Force"
if errorlevel 1 goto failed

echo.
echo Done: upload dist\flux-windows.zip to the GitHub release.
pause
exit /b 0

:missing_assets
echo.
echo ERROR: the assets folder is missing or incomplete.
echo Put the whole assets folder next to build.bat. It must contain icon.ico and icon-256.png.
pause
exit /b 1

:failed
echo.
echo Build failed. Read the messages above, then try again.
pause
exit /b 1
