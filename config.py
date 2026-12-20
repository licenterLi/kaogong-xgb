# -*- coding: utf-8 -*-
"""全项目唯一的配置入口：路径、数据库位置、服务端口都从这里取。

优先级：命令行参数 > 环境变量 > config.json > 默认值。

默认值只依赖**本文件所在的目录**，所以整个文件夹随便挪、clone 到谁的电脑上都能跑，
不需要改任何一行代码。这是本项目的可移植性约定：

- 数据库默认在 `./data/kaogong.db`，可用环境变量 `KAOGONG_DB` 指向别处
- 模型默认在 `./data/model_*.json`，缺失时预测页会提示"先训练"
- 端口默认 127.0.0.1:5000，被占用会自动往后找（见 app.py 的 serve()）
- 想长期改，复制 `config.example.json` 成 `config.json` 再改，不要改本文件
"""
from __future__ import annotations

import json
import os
from pathlib import Path

# 项目根目录：本文件所在目录。所有相对路径都挂在这上面。
ROOT = Path(__file__).resolve().parent

CONFIG_FILE = ROOT / "config.json"

DEFAULTS: dict = {
    "host": "127.0.0.1",
    "port": 5000,
    "open_browser": True,
    "db_path": "",          # 空 = data/kaogong.db；可填绝对路径或相对本项目的路径
}


def _load_user_config() -> dict:
    if not CONFIG_FILE.exists():
        return {}
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("config.json 顶层必须是对象")
        return data
    except Exception as e:                          # noqa: BLE001
        print(f"[配置] {CONFIG_FILE.name} 读不了（{type(e).__name__}: {e}），本次全部用默认值。")
        return {}


def _env(name: str, cast, fallback):
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return fallback
    try:
        return cast(raw.strip())
    except (TypeError, ValueError):
        print(f"[配置] 环境变量 {name}={raw!r} 不合法，忽略。")
        return fallback


def _as_bool(v) -> bool:
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("1", "true", "yes", "on", "y")


_CFG = {**DEFAULTS, **_load_user_config()}

# ---------------------------------------------------------------- 目录

DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "output"
INBOX_DIR = ROOT / "待上传"
ARCHIVE_DIR = INBOX_DIR / "已导入"
MODEL_DIR = DATA_DIR                        # model_reg.json / model_clf.json / model_meta.json

# ---------------------------------------------------------------- 数据库

_raw_db = _env("KAOGONG_DB", str, "") or str(_CFG.get("db_path") or "").strip()
if _raw_db:
    DB_PATH = Path(_raw_db)
    if not DB_PATH.is_absolute():
        DB_PATH = ROOT / DB_PATH
else:
    DB_PATH = DATA_DIR / "kaogong.db"

# ---------------------------------------------------------------- 服务

SERVER = {
    "host": _env("KAOGONG_HOST", str, str(_CFG.get("host") or DEFAULTS["host"])),
    "port": _env("KAOGONG_PORT", int, int(_CFG.get("port") or DEFAULTS["port"])),
    "open_browser": _env("KAOGONG_OPEN_BROWSER", _as_bool,
                         _as_bool(_CFG.get("open_browser", DEFAULTS["open_browser"]))),
}

# ---------------------------------------------------------------- 建模产物

MODEL_REG_PATH = MODEL_DIR / "model_reg.json"
MODEL_CLF_PATH = MODEL_DIR / "model_clf.json"
MODEL_META_PATH = MODEL_DIR / "model_meta.json"


def ensure_dirs() -> None:
    """所有要写盘的目录，启动/导入前先建好；权限不足时给一句人话提示。"""
    for d in (DATA_DIR, OUTPUT_DIR, INBOX_DIR):
        try:
            d.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise SystemExit(
                f"[错误] 建不了目录 {d}：{e}\n"
                f"请把整个项目放到有写权限的位置（例如用户目录下），或用 KAOGONG_DB 指向可写路径。"
            )


def describe() -> str:
    """启动时打印一次，方便用户确认自己连的是哪个库。"""
    return (f"项目目录：{ROOT}\n"
            f"数据库　：{DB_PATH}"
            + ("" if DB_PATH.exists() else "（不存在，会自动新建空库）"))


if __name__ == "__main__":
    ensure_dirs()
    print(describe())
    print(f"服务　　：http://{SERVER['host']}:{SERVER['port']}")
