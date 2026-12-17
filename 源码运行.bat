@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================
echo   仁达直播配音助手 · 源码运行（不打包）
echo   改完代码后关掉本窗口重开，就是最新版
echo ============================================
echo.

if not exist "C:\Python314\python.exe" (
  echo   找不到 C:\Python314\python.exe
  echo   请确认本机 Python 3.14 装在 C:\Python314
  pause
  exit /b 1
)

"C:\Python314\python.exe" main.py
echo.
echo 程序已退出，错误码 %errorlevel%
pause
