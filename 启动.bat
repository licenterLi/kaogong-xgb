@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title 行测题库工作台

rem —— 找 Python：项目内 .venv → 上一级 .venv → py -3 → python ——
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
    echo [错误] 没找到 Python。
    echo        先装 Python 3.10+ 并在安装时勾选 Add Python to PATH，
    echo        或双击 安装依赖.bat 自动建虚拟环境。
    echo.
    pause
    exit /b 1
)

rem —— 依赖检查：缺 flask/xgboost 就提示怎么装，而不是抛 Traceback ——
%PY% -c "import flask, pandas, xgboost" >nul 2>nul
if errorlevel 1 (
    echo [提示] 当前用的 Python 缺依赖：%PY%
    echo        双击 安装依赖.bat，或手动执行：
    echo        %PY% -m pip install -r requirements.txt
    echo.
    pause
    exit /b 1
)

echo 用 %PY% 启动。浏览器会自动打开；端口被占用会自动换一个，请留意窗口里的地址……
echo.
%PY% app.py %*

echo.
echo 服务已停止。
pause
