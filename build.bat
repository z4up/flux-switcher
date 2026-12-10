@echo off
REM Builds one file, dist\flux.exe, that runs without Python installed.
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm --onefile --windowed --name flux flux.py
echo.
echo Done: dist\flux.exe
pause
