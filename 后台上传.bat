@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title 后台上传题目

set "PY="
if exist "%~dp0.venv\Scripts\python.exe" set "PY=%~dp0.venv\Scripts\python.exe"
if not defined PY if exist "%~dp0..\.venv\Scripts\python.exe" set "PY=%~dp0..\.venv\Scripts\python.exe"
if not defined PY (
    py -3 --version >nul 2>nul
    if not errorlevel 1 set "PY=py -3"
)
if not defined PY (
    python --version >nul 2>nul
    if not errorlevel 1 set "PY=python"
)
if not defined PY (
    echo [错误] 没找到 Python，先运行 安装依赖.bat。
    pause
    exit /b 1
)

rem 收件箱与数据库位置由 config.py 决定（默认本项目下的 待上传\ 与 data\kaogong.db）
"%PY%" "%~dp0后台上传.py" %*

echo.
echo 处理完的文件已移到 待上传\已导入\（若给的是外部路径则原地不动）
pause
