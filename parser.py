# -*- coding: utf-8 -*-
"""题目解析：把 Markdown / CSV / Excel 统一成题目字典列表。

支持的输入
----------
1. 与 xingcezhenti 相同版式的 Markdown（`## 第 N 题　<sub>qid · 题型</sub>`）
2. CSV / Excel：列名可用 模块/试卷/地区/年份/题型/题干/选项A..D/答案/解析
3. 纯文本粘贴：按 `1. 题干` / `A. 选项` 之类的常见版式尽力解析
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from pathlib import Path

TAG_RE = re.compile(r"<[^>]+>")
IMG_RE = re.compile(r"<img[^>]*>", re.I)
RE_QHEAD = re.compile(r"^(#{2,3})\s*第\s*(\d+)\s*题[\s\u3000]*<sub>(.*?)</sub>\s*$")
RE_QHEAD_ANY = re.compile(r"^(#{2,3})\s*第\s*(\d+)\s*题")
RE_MATERIAL = re.compile(r"^(#{2,3})\s*材料\s*(\d+)")
RE_OPT = re.compile(r"^[-*]?\s*\**\s*([A-Ea-e])\s*\**\s*[.．、)）]?\s*(.*)$")
RE_ANS = re.compile(r"^\**\s*答案\**\s*[:：]\s*(.+)$")
RE_QID = re.compile(r"qid\s*([0-9]+)")
RE_SUBTYPE = re.compile(r"[·・]\s*(.+)$")
RE_SECTION = re.compile(r"^\**\s*官方解析\**\s*[:：]?\s*")

NORM_DROP = re.compile(r"[\s\u3000，。、；：？！“”‘’（）()【】\[\]…—\-·,.;:?!/\\|]")


def clean(text: str) -> str:
    t = IMG_RE.sub(" [图] ", text or "")
    t = TAG_RE.sub(" ", t)
    t = (t.replace("&nbsp;", " ").replace("&amp;", "&")
          .replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"'))
    t = re.sub(r"[\u3000\xa0]+", " ", t)
    return re.sub(r"[ \t]+", " ", t).strip()


def norm_for_key(text: str) -> str:
    return NORM_DROP.sub("", text or "")


def dedup_key(stem: str, options: list[str]) -> str:
    raw = norm_for_key(stem) + "||" + "|".join(norm_for_key(o) for o in options)
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def read_text_bytes(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")


def parse_front_matter(lines: list[str]):
    meta: dict[str, str] = {}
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


def _row(meta, paper, num, qid, qtype, stem, opts, answer, expl, material):
    options = [opts.get(k, "") for k in ("A", "B", "C", "D")]
    return {
        "module": meta.get("模块") or meta.get("module") or "未分类",
        "paper": paper,
        "region": meta.get("地区") or meta.get("region") or "未标注",
        "year": _int_or_none(meta.get("年份") or meta.get("year")),
        "qnum": num,
        "qid": qid,
        "qtype": qtype or "未分类",
        "stem": stem,
        "opt_a": options[0], "opt_b": options[1], "opt_c": options[2], "opt_d": options[3],
        "answer": answer,
        "explanation": expl,
        "material": material,
        "has_img": int("[图]" in stem or "[图]" in expl),
        "dedup_key": dedup_key(stem, options),
    }


def _int_or_none(v):
    try:
        y = int(str(v).strip())
        return y if 1990 < y < 2100 else None
    except (TypeError, ValueError):
        return None


def parse_markdown(text: str, fallback_paper: str = "") -> list[dict]:
    lines = text.splitlines()
    meta, start = parse_front_matter(lines)
    paper = meta.get("试卷") or meta.get("paper") or fallback_paper or "未命名试卷"

    rows: list[dict] = []
    cur = None
    material = ""
    in_material = False

    def flush():
        nonlocal cur
        if cur is None:
            return
        stem = clean("\n".join(cur["stem"]))
        expl = clean("\n".join(cur["expl"]))
        if stem:
            rows.append(_row(meta, paper, cur["num"], cur["qid"], cur["qtype"],
                             stem, cur["opts"], cur["ans"], expl, cur["material"]))
        cur = None

    for line in lines[start:]:
        m = RE_QHEAD.match(line) or RE_QHEAD_ANY.match(line)
        if m:
            flush()
            sub = m.group(3) if (m.re is RE_QHEAD and m.lastindex and m.lastindex >= 3) else ""
            qid = qtype = None
            if sub:
                mq = RE_QID.search(sub)
                qid = int(mq.group(1)) if mq else None
                ms = RE_SUBTYPE.search(sub)
                qtype = ms.group(1).strip() if ms else clean(sub)
            cur = {"num": int(m.group(2)), "qid": qid, "qtype": qtype, "stem": [],
                   "opts": {}, "ans": "", "expl": [], "material": material if in_material else ""}
            continue

        if RE_MATERIAL.match(line):
            flush()
            in_material = True
            material = ""
            continue

        if cur is None:
            if in_material:
                material += line + "\n"
            continue

        s = line.strip()
        mo = RE_OPT.match(s)
        if mo and (mo.group(2) or "").strip():
            cur["opts"][mo.group(1).upper()] = clean(mo.group(2).replace("✅", ""))
            continue
        ma = RE_ANS.match(s)
        if ma:
            cur["ans"] = clean(ma.group(1))[:1].upper()
            continue
        if RE_SECTION.match(s):
            continue
        (cur["expl"] if cur["opts"] else cur["stem"]).append(line)

    flush()
    return rows


def parse_plain_text(text: str, paper: str = "粘贴导入") -> list[dict]:
    """按 `1.` 分题、`A.` 分选项的朴素版式解析。"""
    blocks = re.split(r"(?m)^\s*(\d{1,3})[.、．]\s*", text)
    rows = []
    for i in range(1, len(blocks) - 1, 2):
        num = int(blocks[i])
        body = blocks[i + 1]
        stem_lines, opts, ans, expl = [], {}, "", []
        for line in body.splitlines():
            s = line.strip()
            mo = re.match(r"^([A-D])[.、．]\s*(.+)$", s)
            if mo:
                opts[mo.group(1)] = clean(mo.group(2))
                continue
            ma = re.match(r"^答案[:：]\s*(.+)$", s)
            if ma:
                ans = clean(ma.group(1))[:1].upper()
                continue
            if re.match(r"^解析[:：]", s):
                expl.append(re.sub(r"^解析[:：]", "", s))
                continue
            (expl if opts else stem_lines).append(s)
        if stem_lines and len(opts) >= 2:
            rows.append(_row({}, paper, num, None, "未分类", clean("\n".join(stem_lines)),
                             opts, ans, clean("\n".join(expl)), ""))
    return rows


CSV_ALIAS = {
    "module": ["模块", "科目", "module", "section"],
    "paper": ["试卷", "卷名", "paper", "exam"],
    "region": ["地区", "省份", "region", "province"],
    "year": ["年份", "year"],
    "qtype": ["题型", "类型", "qtype", "type"],
    "stem": ["题干", "题目", "stem", "question"],
    "opt_a": ["选项A", "A", "opt_a", "optiona"],
    "opt_b": ["选项B", "B", "opt_b", "optionb"],
    "opt_c": ["选项C", "C", "opt_c", "optionc"],
    "opt_d": ["选项D", "D", "opt_d", "optiond"],
    "answer": ["答案", "answer", "key"],
    "explanation": ["解析", "官方解析", "explanation", "analysis"],
    "material": ["材料", "material"],
}


def _pick(colnames, names):
    lower = {str(c).strip().lower(): c for c in colnames}
    for n in names:
        if n.lower() in lower:
            return lower[n.lower()]
    return None


def parse_table(data: bytes, filename: str = "") -> list[dict]:
    import pandas as pd

    buf = io.BytesIO(data)
    if filename.lower().endswith((".xlsx", ".xls")):
        df = pd.read_excel(buf)
    else:
        df = pd.read_csv(buf, encoding="utf-8-sig", on_bad_lines="skip")
        if df.shape[1] == 1:
            buf.seek(0)
            df = pd.read_csv(buf, encoding="gb18030", on_bad_lines="skip")

    cols = {}
    for field, aliases in CSV_ALIAS.items():
        cols[field] = _pick(df.columns, aliases)
    if not cols["stem"]:
        raise ValueError("表格里找不到题干列（可用列名：题干 / stem / 题目）")

    rows = []
    for _, r in df.iterrows():
        stem = clean(str(r[cols["stem"]])) if cols["stem"] else ""
        if not stem or stem.lower() == "nan":
            continue
        opts = [clean(str(r[cols[f]])) if cols[f] and str(r[cols[f]]) != "nan" else ""
                for f in ("opt_a", "opt_b", "opt_c", "opt_d")]
        meta = {
            "模块": str(r[cols["module"]]) if cols["module"] else "未分类",
            "地区": str(r[cols["region"]]) if cols["region"] else "未标注",
            "年份": str(r[cols["year"]]) if cols["year"] else "",
        }
        paper = str(r[cols["paper"]]) if cols["paper"] else (Path(filename).stem or "表格导入")
        n = len(rows) + 1
        rows.append(_row(meta, paper, n, None,
                         str(r[cols["qtype"]]) if cols["qtype"] else "未分类",
                         stem, dict(zip("ABCD", opts)),
                         clean(str(r[cols["answer"]]))[:1].upper() if cols["answer"] else "",
                         clean(str(r[cols["explanation"]])) if cols["explanation"] else "",
                         clean(str(r[cols["material"]])) if cols["material"] else ""))
    return rows


def parse_any(data: bytes, filename: str) -> list[dict]:
    name = (filename or "").lower()
    if name.endswith((".csv", ".xlsx", ".xls")):
        return parse_table(data, filename)
    text = read_text_bytes(data)
    if name.endswith((".md", ".markdown", ".txt")) or "---" in text[:200]:
        rows = parse_markdown(text, fallback_paper=Path(filename).stem)
        if rows:
            return rows
    return parse_plain_text(text, paper=Path(filename).stem or "粘贴导入")
