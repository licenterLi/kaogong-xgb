@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title 安装依赖

rem —— 找 Python ——
set "PY="
py -3 --version >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
    python --version >nul 2>nul
    if not errorlevel 1 set "PY=python"
)
if not defined PY (
    echo [错误] 没找到 Python。
    echo        请到 https://www.python.org/downloads/ 装 3.10 以上版本，
    echo        安装第一步务必勾选 "Add python.exe to PATH"，然后重新运行本脚本。
    pause
    exit /b 1
)

echo 用 %PY% 建虚拟环境 .venv ……
%PY% -m venv .venv
if errorlevel 1 (
    echo [错误] 建虚拟环境失败。
    pause
    exit /b 1
)

echo 正在装依赖（xgboost 有点大，第一次要几分钟）……
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [错误] 依赖安装失败，看上面的报错。国内网络慢可以换镜像：
    echo        .venv\Scripts\python.exe -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
    pause
    exit /b 1
)

echo.
echo 装好了。双击 启动.bat 就能用。
pause
