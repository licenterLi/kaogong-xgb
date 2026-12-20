#!/usr/bin/env bash
# macOS / Linux 启动脚本：bash 启动.sh
set -e
cd "$(dirname "$0")"

if [ -x ".venv/bin/python" ]; then
    PY=".venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
    PY="python3"
elif command -v python >/dev/null 2>&1; then
    PY="python"
else
    echo "[错误] 没找到 python3。先装 Python 3.10+，或运行 bash 安装依赖.sh。"
    exit 1
fi

if ! "$PY" -c "import flask, pandas, xgboost" >/dev/null 2>&1; then
    echo "[提示] 依赖没装全。先运行：bash 安装依赖.sh"
    exit 1
fi

exec "$PY" app.py "$@"
