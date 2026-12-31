@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if exist "%~dp0dist\崩坏3一条龙\崩坏3一条龙.exe" (
    start "" /d "%~dp0dist\崩坏3一条龙" "%~dp0dist\崩坏3一条龙\崩坏3一条龙.exe"
    exit /b 0
)
if exist "%~dp0.venv\Scripts\pythonw.exe" (
    start "" "%~dp0.venv\Scripts\pythonw.exe" -E -s -X utf8 "%~dp0app.py"
    exit /b 0
)
echo 请先解压完整的发行目录，或按 README.md 安装依赖。
pause
exit /b 1
