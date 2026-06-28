@echo off
chcp 65001 >nul
echo ============================================
echo   Building PC Monitor .exe with PyInstaller
echo ============================================
echo.

pip install pyinstaller -q

REM Build with --noconsole so no terminal window
pyinstaller --onefile --noconsole --name "PC_Monitor" pc_monitor_gui.py

echo.
echo Done! .exe at: dist\PC_Monitor.exe
echo.
pause
