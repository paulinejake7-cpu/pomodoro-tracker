@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -m pip install --upgrade pyinstaller
python -m PyInstaller --noconsole --onefile --name Pomodoro --add-data "themes;themes" pomodoro_app.py
echo.
echo Готово: dist\Pomodoro.exe
pause
