@echo off
chcp 65001 >nul
echo ================================================
echo  ลบ UK + Turkish Q จาก keyboard layout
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
echo [0] สร้าง fix_default.reg...
python "%~dp0fix_keyboard.py" --write-reg-only
if %errorlevel% neq 0 (
    echo สร้าง .reg ล้มเหลว!
    pause
    exit /b 1
)
echo [1] import registry .DEFAULT...
reg import "%~dp0fix_default.reg"
if %errorlevel% neq 0 (
    echo ล้มเหลว!
    pause
    exit /b 1
)
echo [2] แก้ HKCU + .DEFAULT...
python "%~dp0fix_keyboard.py" --elevated --no-backup
echo.
echo [3] ติดตั้ง Guard ป้องกัน UK กลับ (ถ้ายังไม่มี)...
python "%~dp0fix_keyboard.py" --install-guard 2>nul
echo.
echo ================================================
echo  สำเร็จ!  Sign out แล้ว Sign in ใหม่
echo  จากนั้น Win+Space ควรเหลือ 2 layout
echo ================================================
pause
