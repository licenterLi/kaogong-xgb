# -*- coding: utf-8 -*-
"""把 xingcezhenti 那种 Markdown 题集解析成结构化题目表（一次性批量转换用）。

默认输入：与本项目同级的 ../xingcezhenti/0X-模块/*.md
默认输出：./output/题目表.csv + 解析统计.json
可以改：  python parse_questions.py --src <题集根目录> --out <输出目录>

日常导入题库不用这个脚本，用 后台上传.py 或网页接口即可。
"""
import argparse
import json
import re
import sys
import hashlib
from pathlib import Path

import pandas as pd

import config

ROOT = Path(config.ROOT.parent / "xingcezhenti")      # 默认找同级目录，找不到再让用户指定
OUT = config.OUTPUT_DIR
OUT.mkdir(parents=True, exist_ok=True)

MODULE_DIRS = ["01-政治理论", "02-常识判断", "03-言语理解与表达",
               "04-数量关系", "05-判断推理", "06-资料分析"]

RE_QHEAD = re.compile(r"^(#{2,3})\s*第\s*(\d+)\s*题[\s\u3000]*<sub>(.*?)</sub>\s*$")
RE_QHEAD_ANY = re.compile(r"^(#{2,3})\s*第\s*(\d+)\s*题")
RE_MATERIAL = re.compile(r"^(#{2,3})\s*材料\s*(\d+)")
RE_OPT = re.compile(r"^-\s*\*\*([A-Ea-e])\*\*\s*[.．、]?\s*(.*)$")
RE_ANS = re.compile(r"^\*\*答案\*\*\s*[:：]\s*(.+)$")
RE_QID = re.compile(r"qid\s*([0-9]+)")
RE_SUBTYPE = re.compile(r"[·・]\s*(.+)$")

TAG_RE = re.compile(r"<[^>]+>")
IMG_RE = re.compile(r"<img[^>]*>", re.I)


def read_text(path: Path) -> str:
    for enc in ("utf-8", "utf-8-sig", "gbk"):
        try:
            return path.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
    return path.read_text(encoding="utf-8", errors="ignore")


def clean(text: str) -> str:
    """去标签、保留[图]占位符、压缩空白。"""
    t = IMG_RE.sub(" [图] ", text)
    t = TAG_RE.sub(" ", t)
    t = t.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    t = re.sub(r"[\u3000\xa0]+", " ", t)
    t = re.sub(r"[ \t]+", " ", t)
    return t.strip()


def parse_front_matter(lines):
    meta = {}
    if not lines or lines[0].strip() != "---":
        return meta, 0
    end = None
    for i in range(1, min(len(lines), 40)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        return meta, 0
    for line in lines[1:end]:
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"')
    return meta, end + 1


def parse_file(path: Path):
    raw = read_text(path)
    lines = raw.splitlines()
    meta, start = parse_front_matter(lines)

    rows = []
    cur = None          # 当前题目
    material = ""       # 最近的材料正文（资料分析用）
    in_material = False

    def flush():
        nonlocal cur
        if cur is not None:
            rows.append(cur)
            cur = None

    for line in lines[start:]:
        m_head = RE_QHEAD.match(line) or RE_QHEAD_ANY.match(line)
        if m_head:
            flush()
            num = int(m_head.group(2))
            sub = m_head.group(3) if m_head.lastindex and m_head.lastindex >= 3 else ""
            qid = None
            subtype = ""
            if sub:
                mq = RE_QID.search(sub)
                qid = int(mq.group(1)) if mq else None
                ms = RE_SUBTYPE.search(sub)
                subtype = ms.group(1).strip() if ms else clean(sub)
            cur = {
                "题号": num, "qid": qid, "题型": subtype,
                "题干行": [], "选项": {}, "答案": "", "解析行": [],
                "材料": material if in_material else "",
            }
            continue

        m_mat = RE_MATERIAL.match(line)
        if m_mat:
            flush()
            in_material = True
            material = ""
            continue

        if cur is None:
            if in_material:
                material += line + "\n"
            continue

        m_opt = RE_OPT.match(line.strip())
        if m_opt:
            letter = m_opt.group(1).upper()
            body = m_opt.group(2).replace("✅", "").strip()
            cur["选项"][letter] = clean(body)
            continue
        m_ans = RE_ANS.match(line.strip())
        if m_ans:
            cur["答案"] = clean(m_ans.group(1)).upper()[:1]
            continue
        if line.strip().startswith("**官方解析**"):
            cur["解析行"].append("")
            continue
        if cur["选项"]:
            cur["解析行"].append(line)
        else:
            cur["题干行"].append(line)

    flush()

    out = []
    for r in rows:
        stem = clean("\n".join(r["题干行"]))
        expl = clean("\n".join(r["解析行"]))
        opts = r["选项"]
        out.append({
            "模块": meta.get("模块", path.parent.name.split("-")[-1]),
            "试卷": meta.get("试卷", path.stem),
            "地区": meta.get("地区", ""),
            "年份": meta.get("年份", ""),
            "文件": path.name,
            "题号": r["题号"],
            "qid": r["qid"],
            "题型": r["题型"],
            "题干": stem,
            "选项数": len(opts),
            "选项A": opts.get("A", ""), "选项B": opts.get("B", ""),
            "选项C": opts.get("C", ""), "选项D": opts.get("D", ""),
            "答案": r["答案"],
            "解析": expl,
            "材料": clean(r["材料"]),
        })
    return out


def main():
    global ROOT, OUT
    ap = argparse.ArgumentParser(description="把 Markdown 题集批量转成 output/题目表.csv")
    ap.add_argument("--src", default=None, help=f"题集根目录（含 01-政治理论 等子目录），默认 {ROOT}")
    ap.add_argument("--out", default=None, help=f"输出目录，默认 {OUT}")
    args = ap.parse_args()
    if args.src:
        ROOT = Path(args.src).expanduser().resolve()
    if args.out:
        OUT = Path(args.out).expanduser().resolve()
        OUT.mkdir(parents=True, exist_ok=True)

    if not ROOT.is_dir():
        raise SystemExit(f"[错误] 找不到题集目录：{ROOT}\n"
                         f"用 --src 指到你下载的 xingcezhenti 目录，或把该目录放在本项目同级。")

    files = []
    for d in MODULE_DIRS:
        p = ROOT / d
        if not p.is_dir():
            continue
        files += [f for f in sorted(p.glob("*.md")) if f.name != "README.md"]
    print(f"扫描文件 {len(files)} 个", flush=True)

    rows = []
    bad = []
    for i, f in enumerate(files, 1):
        try:
            rows += parse_file(f)
        except Exception as e:  # noqa: BLE001
            bad.append((f.name, repr(e)))
        if i % 500 == 0:
            print(f"  已解析 {i}/{len(files)}，题目 {len(rows)}", flush=True)

    df = pd.DataFrame(rows)
    df = df[df["题干"].str.len() > 0].copy()
    df["年份"] = pd.to_numeric(df["年份"], errors="coerce").astype("Int64")

    # 去重键：题干 + 排序后的选项（去掉标点与空白）
    def norm(s: str) -> str:
        return re.sub(r"[\s\u3000，。、；：？！“”‘’（）()【】\[\]…—\-·,.;:?!/\\|]", "", s or "")

    df["_key"] = (df["题干"].map(norm) + "||" +
                  df[["选项A", "选项B", "选项C", "选项D"]].agg("|".join, axis=1).map(norm))
    df["重复组"] = df["_key"].map(lambda k: hashlib.md5(k.encode("utf-8")).hexdigest()[:12])
    dup_mask = df.duplicated("重复组", keep="first")

    df.to_csv(OUT / "题目表.csv", index=False, encoding="utf-8-sig")

    stats = {
        "文件数": len(files),
        "题目总数": int(len(df)),
        "去重后题目数": int(df["重复组"].nunique()),
        "重复率": round(float(dup_mask.mean()), 4),
        "含图题数": int(df["题干"].str.contains(r"\[图\]").sum()),
        "含材料题数": int((df["材料"].str.len() > 0).sum()),
        "模块分布": df["模块"].value_counts().to_dict(),
        "题型数": int(df["题型"].nunique()),
        "题型分布": df["题型"].value_counts().to_dict(),
        "年份范围": [int(df["年份"].min()), int(df["年份"].max())] if df["年份"].notna().any() else None,
        "无答案题数": int((df["答案"] == "").sum()),
        "选项数异常": int((df["选项数"] != 4).sum()),
        "解析失败文件": bad[:20],
        "解析失败数": len(bad),
    }
    (OUT / "解析统计.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({k: v for k, v in stats.items() if k not in ("题型分布", "模块分布")},
                     ensure_ascii=False, indent=2))
    print("\n模块:", stats["模块分布"])
    print("\n题型:", stats["题型分布"])


if __name__ == "__main__":
    sys.exit(main())
