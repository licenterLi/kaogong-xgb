# -*- coding: utf-8 -*-
"""后台上传入库（不开网页、不开浏览器）。

用法
----
1. 把卷子丢进本项目下的 待上传\\ （.md / .csv / .xlsx 都行），或直接给文件/文件夹路径
2. 运行：python 后台上传.py            （Windows 也可以双击 后台上传.bat）
       python 后台上传.py 某份卷.md 另一份.xlsx
       python 后台上传.py D:\\我的题库\\某省卷    （给文件夹，批量导入里面所有卷）
3. 收件箱里的文件处理完自动移到 待上传\\已导入\\；数据库位置见 config.py（默认 ./data/kaogong.db）
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

BASE = Path(__file__).parent
sys.path.insert(0, str(BASE))

import config                  # noqa: E402
import db                      # noqa: E402
import parser as QP            # noqa: E402

INBOX = config.INBOX_DIR
DONE = config.ARCHIVE_DIR
EXTS = {".md", ".markdown", ".txt", ".csv", ".xlsx", ".xls"}


def expand(paths: list[Path]) -> list[Path]:
    """给的可能是文件，也可能是文件夹（批量导入整个目录）。"""
    out: list[Path] = []
    for p in paths:
        if p.is_dir():
            out += sorted(f for f in p.rglob("*")
                          if f.is_file() and f.suffix.lower() in EXTS)
        else:
            out.append(p)
    return out


def main() -> int:
    config.ensure_dirs()
    con = db.connect()
    db.init_db(con)

    targets: list[Path] = []
    if len(sys.argv) > 1:
        targets = expand([Path(a).expanduser() for a in sys.argv[1:]])
    else:
        targets = sorted(p for p in INBOX.iterdir() if p.is_file() and p.suffix.lower() in EXTS)

    if not targets:
        print(f"没有待上传的文件。把卷子放进：{INBOX}")
        print("支持：" + "、".join(sorted(EXTS)))
        print("也可以直接指定：python 后台上传.py 某份卷.md 某省卷文件夹")
        return 0

    print(f"数据库：{config.DB_PATH}")
    print(f"待处理 {len(targets)} 个文件")

    total_new = total_dup = 0
    for p in targets:
        if not p.exists():
            print(f"[跳过] 找不到 {p}")
            continue
        if p.suffix.lower() not in EXTS:
            print(f"[跳过] 不支持的格式 {p.name}")
            continue
        try:
            rows = QP.parse_any(p.read_bytes(), p.name)
        except Exception as e:                       # noqa: BLE001
            print(f"[失败] {p.name}：{type(e).__name__}: {e}")
            continue
        if not rows:
            print(f"[失败] {p.name}：没解析出题目，检查题号/选项格式")
            continue
        r = db.insert_questions(con, rows, filename=p.name)
        total_new += r["new"]
        total_dup += r["dup"]
        print(f"[OK] {p.name}：解析 {r['total']} 题，新增 {r['new']}，重复跳过 {r['dup']}")

        if p.parent == INBOX:                        # 只挪收件箱里的文件
            DONE.mkdir(parents=True, exist_ok=True)
            try:
                shutil.move(str(p), str(DONE / p.name))
            except Exception:                        # noqa: BLE001
                pass

    ov = db.overview(con)
    print("-" * 46)
    print(f"本次新增 {total_new} 题，重复跳过 {total_dup} 题")
    span = f"{ov['year_min']}–{ov['year_max']} 年" if ov["year_min"] and ov["year_max"] else "年份未标注"
    print(f"题库合计 {ov['total']} 题（去重后 {ov['unique']}），{ov['papers']} 套卷，{span}")
    print(f"数据库：{config.DB_PATH}")
    print("提示：题库变了以后，去网页「命题预测」点一次「重新训练模型」，预测才会跟着更新。")
    con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
