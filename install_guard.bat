@echo off
chcp 65001 >nul
echo ================================================
echo  ติดตั้ง KB-FIX Guard (ตรวจ UK ทุกครั้งที่ login)
echo  ต้องการสิทธิ์ Administrator
echo ================================================
echo.
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo กด Yes ใน UAC popup...
    powershell -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)
cd /d "%~dp0"
python "%~dp0fix_keyboard.py" --install-guard
echo.
pause
