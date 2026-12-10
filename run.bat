@echo off
REM Installs what flux needs (first run only), then starts it without a console window.
python -m pip install --quiet -r "%~dp0requirements.txt"
start "" pythonw "%~dp0flux.py"
