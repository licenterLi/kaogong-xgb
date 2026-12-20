#!/usr/bin/env bash
# macOS / Linux 安装依赖：bash 安装依赖.sh
set -e
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"
if ! command -v "$PY" >/dev/null 2>&1; then
    echo "[错误] 没找到 $PY。先装 Python 3.10+。"
    exit 1
fi

echo "用 $PY 建虚拟环境 .venv …"
"$PY" -m venv .venv

echo "装依赖（xgboost 有点大，第一次要几分钟）…"
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt

echo
echo "装好了。启动：bash 启动.sh"
