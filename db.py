# -*- coding: utf-8 -*-
"""SQLite 存储层：入库去重、统计查询、组卷抽样。"""
from __future__ import annotations

import random
import sqlite3
from datetime import datetime
from pathlib import Path

import config

# 数据库位置由 config.py 统一决定（默认 ./data/kaogong.db，可用 KAOGONG_DB 覆盖）
DB_PATH = config.DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    module TEXT NOT NULL,
    paper TEXT NOT NULL,
    region TEXT,
    year INTEGER,
    qnum INTEGER,
    qid INTEGER,
    qtype TEXT,
    stem TEXT NOT NULL,
    opt_a TEXT, opt_b TEXT, opt_c TEXT, opt_d TEXT,
    answer TEXT,
    explanation TEXT,
    material TEXT,
    has_img INTEGER DEFAULT 0,
    dedup_key TEXT NOT NULL,
    upload_id INTEGER,
    created_at TEXT,
    UNIQUE(paper, qnum, dedup_key)
);
CREATE INDEX IF NOT EXISTS idx_q_region_year ON questions(region, year);
CREATE INDEX IF NOT EXISTS idx_q_module_type ON questions(module, qtype);
CREATE INDEX IF NOT EXISTS idx_q_dedup ON questions(dedup_key);
CREATE INDEX IF NOT EXISTS idx_q_year ON questions(year);

CREATE TABLE IF NOT EXISTS uploads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT,
    n_total INTEGER,
    n_new INTEGER,
    n_dup INTEGER,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS predictions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target_year INTEGER,
    region TEXT,
    payload TEXT,
    metrics TEXT,
    created_at TEXT
);
"""

FIELDS = ["module", "paper", "region", "year", "qnum", "qid", "qtype", "stem",
          "opt_a", "opt_b", "opt_c", "opt_d", "answer", "explanation", "material",
          "has_img", "dedup_key"]


def connect(path: Path | str = DB_PATH) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    return con


def init_db(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)
    con.commit()


def insert_questions(con: sqlite3.Connection, rows: list[dict], filename: str = "") -> dict:
    """整批入库，返回新增/重复统计。同一份卷重复上传不会重复计数。"""
    now = datetime.now().isoformat(timespec="seconds")
    cur = con.cursor()
    cur.execute("INSERT INTO uploads(filename, n_total, n_new, n_dup, created_at) VALUES (?,?,?,?,?)",
                (filename, len(rows), 0, 0, now))
    upload_id = cur.lastrowid

    n_new = n_dup = 0
    sql = f"INSERT INTO questions ({','.join(FIELDS)}, upload_id, created_at) VALUES ({','.join('?' * len(FIELDS))},?,?)"
    for r in rows:
        vals = [r.get(f) for f in FIELDS]
        try:
            cur.execute(sql, (*vals, upload_id, now))
            n_new += 1
        except sqlite3.IntegrityError:
            n_dup += 1

    cur.execute("UPDATE uploads SET n_new=?, n_dup=? WHERE id=?", (n_new, n_dup, upload_id))
    con.commit()
    return {"upload_id": upload_id, "total": len(rows), "new": n_new, "dup": n_dup}


def seed_from_csv(con: sqlite3.Connection, csv_path: Path) -> dict:
    import pandas as pd

    df = pd.read_csv(csv_path)
    df = df.where(pd.notna(df), None)
    rows = []
    for _, r in df.iterrows():
        rows.append({
            "module": r["模块"], "paper": r["试卷"], "region": r["地区"],
            "year": int(r["年份"]) if r["年份"] is not None else None,
            "qnum": int(r["题号"]), "qid": int(r["qid"]) if r["qid"] is not None else None,
            "qtype": r["题型"], "stem": r["题干"],
            "opt_a": r["选项A"], "opt_b": r["选项B"], "opt_c": r["选项C"], "opt_d": r["选项D"],
            "answer": r["答案"], "explanation": r["解析"], "material": r["材料"],
            "has_img": int(r["题干"].count("[图]") > 0),
            "dedup_key": r["重复组"],
        })
    return insert_questions(con, rows, filename="初始题库（xingcezhenti）")


# ---------------------------------------------------------------- 统计查询

def overview(con: sqlite3.Connection) -> dict:
    c = con.cursor()
    total = c.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
    uniq = c.execute("SELECT COUNT(DISTINCT dedup_key) FROM questions").fetchone()[0]
    papers = c.execute("SELECT COUNT(DISTINCT paper) FROM questions").fetchone()[0]
    regions = c.execute("SELECT COUNT(DISTINCT region) FROM questions").fetchone()[0]
    ymin, ymax = c.execute("SELECT MIN(year), MAX(year) FROM questions").fetchone()
    img = c.execute("SELECT SUM(has_img) FROM questions").fetchone()[0] or 0
    modules = {r[0]: r[1] for r in c.execute(
        "SELECT module, COUNT(*) FROM questions GROUP BY module ORDER BY 2 DESC")}
    qtypes = {r[0]: r[1] for r in c.execute(
        "SELECT qtype, COUNT(*) FROM questions GROUP BY qtype ORDER BY 2 DESC")}
    years = {int(r[0]): r[1] for r in c.execute(
        "SELECT year, COUNT(*) FROM questions WHERE year IS NOT NULL GROUP BY year ORDER BY 1")}
    uploads = [dict(r) for r in c.execute(
        "SELECT * FROM uploads ORDER BY id DESC LIMIT 8")]
    return {
        "total": total, "unique": uniq, "dup_rate": round(1 - uniq / total, 4) if total else 0,
        "papers": papers, "regions": regions, "year_min": ymin, "year_max": ymax,
        "with_img": int(img), "modules": modules, "qtypes": qtypes,
        "years": years, "uploads": uploads,
    }


def regions(con: sqlite3.Connection) -> list[dict]:
    rows = con.execute("""
        SELECT region, COUNT(*) n, COUNT(DISTINCT year) yrs
        FROM questions WHERE region IS NOT NULL
        GROUP BY region ORDER BY n DESC
    """).fetchall()
    return [dict(r) for r in rows]


def type_year_matrix(con: sqlite3.Connection, region: str | None = None,
                     module: str | None = None) -> dict:
    sql = "SELECT year, qtype, COUNT(*) n FROM questions WHERE year IS NOT NULL"
    args: list = []
    if region and region != "全部":
        sql += " AND region=?"
        args.append(region)
    if module and module != "全部":
        sql += " AND module=?"
        args.append(module)
    sql += " GROUP BY year, qtype"
    rows = con.execute(sql, args).fetchall()

    years = sorted({r["year"] for r in rows})
    types = sorted({r["qtype"] for r in rows})
    index = {(r["year"], r["qtype"]): r["n"] for r in rows}
    return {
        "years": years,
        "qtypes": types,
        "matrix": [[index.get((y, t), 0) for y in years] for t in types],
        "totals": {t: sum(index.get((y, t), 0) for y in years) for t in types},
    }


def module_year_matrix(con: sqlite3.Connection, region: str | None = None) -> dict:
    sql = "SELECT year, module, COUNT(*) n FROM questions WHERE year IS NOT NULL"
    args: list = []
    if region and region != "全部":
        sql += " AND region=?"
        args.append(region)
    sql += " GROUP BY year, module"
    rows = con.execute(sql, args).fetchall()
    years = sorted({r["year"] for r in rows})
    modules = sorted({r["module"] for r in rows})
    index = {(r["year"], r["module"]): r["n"] for r in rows}
    return {"years": years, "modules": modules,
            "matrix": [[index.get((y, m), 0) for y in years] for m in modules]}


def list_questions(con: sqlite3.Connection, page: int = 1, size: int = 20,
                   region: str | None = None, module: str | None = None,
                   qtype: str | None = None, year: int | None = None,
                   keyword: str | None = None) -> dict:
    where, args = [], []
    where.append("has_img=0")          # 网页里没有图，图片题一律不进题库浏览
    if region and region != "全部":
        where.append("region=?"); args.append(region)
    if module and module != "全部":
        where.append("module=?"); args.append(module)
    if qtype and qtype != "全部":
        where.append("qtype=?"); args.append(qtype)
    if year:
        where.append("year=?"); args.append(year)
    if keyword:
        where.append("stem LIKE ?"); args.append(f"%{keyword}%")
    w = ("WHERE " + " AND ".join(where)) if where else ""
    total = con.execute(f"SELECT COUNT(*) FROM questions {w}", args).fetchone()[0]
    rows = con.execute(
        f"SELECT id,module,paper,region,year,qtype,stem,opt_a,opt_b,opt_c,opt_d,answer,has_img "
        f"FROM questions {w} ORDER BY year DESC, id LIMIT ? OFFSET ?",
        (*args, size, (page - 1) * size)).fetchall()
    return {"total": total, "page": page, "size": size, "items": [dict(r) for r in rows]}


# ---------------------------------------------------------------- 组卷

def sample_questions(con: sqlite3.Connection, allocation: dict[str, dict[str, int]],
                     region_pref: str | None = None, year_from: int | None = None,
                     seed: int = 2027) -> list[dict]:
    """allocation: {模块: {题型: 题数}}；按题型抽题，优先近年、同地区，题目不重复。"""
    rng = random.Random(seed)
    picked: list[dict] = []
    used: set[str] = set()

    for module, type_counts in allocation.items():
        for qtype, want in type_counts.items():
            if want <= 0:
                continue
            sql = ("SELECT id,module,paper,region,year,qtype,stem,opt_a,opt_b,opt_c,opt_d,"
                   "answer,explanation,dedup_key FROM questions "
                   "WHERE module=? AND qtype=?")
            args: list = [module, qtype]
            if year_from:
                sql += " AND year>=?"
                args.append(year_from)

            # 先取同地区，不足再放宽到全国
            pools = []
            if region_pref and region_pref != "全部":
                pools.append(con.execute(sql + " AND region=?", (*args, region_pref)).fetchall())
            pools.append(con.execute(sql, args).fetchall())

            got = 0
            for pool in pools:
                cand = [dict(r) for r in pool if r["dedup_key"] not in used]
                rng.shuffle(cand)
                cand.sort(key=lambda x: -(x["year"] or 0))       # 近年优先
                for row in cand:
                    if got >= want:
                        break
                    used.add(row["dedup_key"])
                    picked.append(row)
                    got += 1
                if got >= want:
                    break
    return picked


# ---------------------------------------------------------------- 答案分布（蒙题参考）

MODULES = ["判断推理", "言语理解与表达", "常识判断", "资料分析", "数量关系", "政治理论"]
LETTERS = ["A", "B", "C", "D"]


def _counts(rows) -> dict:
    out = {k: 0 for k in LETTERS}
    for r in rows:
        out[r["answer"]] = r["n"]
    return out


def _ans_where(region: str | None, year_from: int | None) -> tuple[str, list]:
    """答案统计的公共 WHERE：只保留 A/B/C/D 单字母，剔除脏值和多选。"""
    where = ["answer IN ('A','B','C','D')"]
    args: list = []
    if region and region != "全部":
        where.append("region=?")
        args.append(region)
    if year_from:
        where.append("year>=?")
        args.append(year_from)
    return " AND ".join(where), args


def qtype_stats(con: sqlite3.Connection, region: str | None = None,
                year_from: int | None = None) -> list[dict]:
    """题型级 A/B/C/D 分布（22 个细类），按样本数降序。复用 _counts。"""
    w, args = _ans_where(region, year_from)
    rows = con.execute(
        f"SELECT module, qtype, answer, COUNT(*) n FROM questions WHERE {w} "
        f"GROUP BY module, qtype, answer", args).fetchall()
    by: dict[tuple[str, str], list] = {}
    for r in rows:
        by.setdefault((r["module"], r["qtype"] or "未分类"), []).append(r)
    out = []
    for (module, qtype), rs in by.items():
        counts = _counts(rs)
        out.append({"module": module, "qtype": qtype, "counts": counts,
                    "n": sum(counts.values())})
    out.sort(key=lambda x: -x["n"])
    return out


def answer_stats(con: sqlite3.Connection, region: str | None = None,
                 year_from: int | None = None) -> dict:
    """统计正确选项 A/B/C/D 的分布。

    - overall：全库（按条件过滤后）的四档计数
    - modules：分模块计数
    - qtypes：分题型（细类）计数
    - by_region_module：地区 × 模块计数，用于"每个省各模块蒙哪个字母"
    只统计单选（answer 为单个 A/B/C/D），多选题、脏数据不计入。
    """
    w, args = _ans_where(region, year_from)

    total_n = con.execute(f"SELECT COUNT(*) FROM questions WHERE {w}", args).fetchone()[0]
    overall = _counts(con.execute(
        f"SELECT answer, COUNT(*) n FROM questions WHERE {w} GROUP BY answer", args))

    modules = []
    for m in MODULES:
        rows = con.execute(
            f"SELECT answer, COUNT(*) n FROM questions WHERE {w} AND module=? GROUP BY answer",
            (*args, m)).fetchall()
        c = _counts(rows)
        modules.append({"module": m, "counts": c, "n": sum(c.values())})

    rng = con.execute(
        f"SELECT region, module, answer, COUNT(*) n FROM questions WHERE {w} "
        f"GROUP BY region, module, answer").fetchall()
    cell: dict[tuple[str, str], dict] = {}
    for r in rng:
        key = (r["region"] or "未标注", r["module"])
        cell.setdefault(key, {k: 0 for k in LETTERS})[r["answer"]] = r["n"]

    regions = [r["region"] for r in con.execute(
        f"SELECT region, COUNT(*) n FROM questions WHERE {w} GROUP BY region ORDER BY n DESC", args)]

    return {
        "region": region or "全部",
        "year_from": year_from,
        "total_n": total_n,
        "overall": overall,
        "modules": modules,
        "qtypes": qtype_stats(con, region, year_from),
        "regions": regions,
        "cells": {f"{k[0]}||{k[1]}": v for k, v in cell.items()},
    }


# ---------------------------------------------------------------- 刷题 / 自测

QUIZ_COLS = ("id,module,paper,region,year,qnum,qtype,stem,opt_a,opt_b,opt_c,opt_d,"
             "answer,explanation,dedup_key")

# 抽题硬条件：单选、四选项齐全、非图片题
QUIZ_FILTER = ("answer IN ('A','B','C','D') AND has_img=0 "
               "AND trim(coalesce(opt_a,''))<>'' AND trim(coalesce(opt_b,''))<>'' "
               "AND trim(coalesce(opt_c,''))<>'' AND trim(coalesce(opt_d,''))<>''")

# 复现题：剔除模板假重复
RECUR_FILTER = "has_img=0 AND instr(coalesce(stem,''),'[图]')=0"
RECUR_MAX_STEM_DUP = 5

QUIZ_SCOPE_ALL = "all"
QUIZ_SCOPE_RECENT = "recent3"
QUIZ_SCOPE_RECUR = "recurring"


def recent_year_from(con: sqlite3.Connection, span: int = 3) -> int | None:
    """「近三年」的起始年份，按库里最新年份算（当前 2026 → 2024）。"""
    ymax = con.execute("SELECT MAX(year) FROM questions").fetchone()[0]
    return (int(ymax) - span + 1) if ymax else None


def _quiz_pick(con: sqlite3.Connection, where_sql: str, args: tuple, want: int,
               used: set) -> list[dict]:
    """在一个候选池（where_sql 已含全部条件）里随机抽 want 道，同一 dedup_key 只出一次。"""
    if want <= 0:
        return []
    sql = (f"WITH base AS (SELECT {QUIZ_COLS} FROM questions WHERE {where_sql}), "
           f"one AS (SELECT *, ROW_NUMBER() OVER (PARTITION BY dedup_key ORDER BY RANDOM()) rn FROM base) "
           f"SELECT {QUIZ_COLS} FROM one WHERE rn=1 ORDER BY RANDOM() LIMIT ?")
    rows = con.execute(sql, (*args, want + 20)).fetchall()
    out: list[dict] = []
    for r in rows:
        k = r["dedup_key"]
        if k in used:
            continue
        used.add(k)
        out.append(dict(r))
        if len(out) >= want:
            break
    return out


def _quiz_base(con: sqlite3.Connection, region: str | None, module: str | None,
               scope: str, qtype: str | None = None) -> tuple[str, list]:
    base = QUIZ_FILTER
    args: list = []
    if region and region != "全部":
        base += " AND region=?"
        args.append(region)
    if scope == QUIZ_SCOPE_RECENT:
        yf = recent_year_from(con)
        if yf:
            base += " AND year>=?"
            args.append(yf)
    elif scope == QUIZ_SCOPE_RECUR:
        base += " AND dedup_key IN (SELECT dedup_key FROM recurring_groups)"
    if module and module != "全部":
        base += " AND module=?"
        args.append(module)
    if qtype:
        base += " AND qtype=?"
        args.append(qtype)
    return base, args


def quiz_sample(con: sqlite3.Connection, region: str | None = None,
                module: str | None = None, scope: str = QUIZ_SCOPE_ALL,
                n: int = 20, ids: list[int] | None = None,
                qtype: str | None = None) -> dict:
    """抽一套练习题。

    - ids 优先：按给定题号取题（错题本"只刷错题"用）
    - module=全部 时按模块均衡分配，避免一套题全是判断推理
    - 一套题内 dedup_key 不重复
    """
    if ids:
        marks = ",".join("?" * len(ids))
        rows = con.execute(
            f"SELECT {QUIZ_COLS} FROM questions WHERE {QUIZ_FILTER} AND id IN ({marks})",
            tuple(ids)).fetchall()
        by_id = {r["id"]: dict(r) for r in rows}
        items = [by_id[i] for i in ids if i in by_id]
        return {"items": items, "pool": len(items), "scope": "ids",
                "short": False, "missing": len(ids) - len(items)}

    base, args = _quiz_base(con, region, module, scope, qtype)
    pool = con.execute(f"SELECT COUNT(DISTINCT dedup_key) FROM questions WHERE {base}",
                       args).fetchone()[0]
    used: set = set()
    picked: list[dict] = []

    if module and module != "全部":
        picked = _quiz_pick(con, base, tuple(args), n, used)
    else:
        mods = [r[0] for r in con.execute(
            f"SELECT module FROM questions WHERE {base} GROUP BY module ORDER BY COUNT(*) DESC",
            args)]
        share = n // len(mods) if mods else 0
        for m in mods:
            picked.extend(_quiz_pick(con, base + " AND module=?", (*args, m), share, used))
        # 均分后不足 n，按题库量大的模块先补
        for m in mods:
            if len(picked) >= n:
                break
            picked.extend(_quiz_pick(con, base + " AND module=?", (*args, m),
                                     n - len(picked), used))
        random.shuffle(picked)

    return {"items": picked[:n], "pool": pool, "scope": scope,
            "short": len(picked) < n, "n": n,
            "region": region or "全部", "module": module or "全部"}


# ---------------------------------------------------------------- 跨省复现题

RECUR_SCHEMA = """
CREATE TABLE IF NOT EXISTS recurring_groups (
    dedup_key TEXT PRIMARY KEY,
    n_regions INTEGER NOT NULL,
    regions TEXT,
    year_min INTEGER, year_max INTEGER, year_span INTEGER,
    n_rows INTEGER,
    module TEXT, qtype TEXT, stem TEXT, answer TEXT,
    rep_id INTEGER, explanation TEXT,
    opt_a TEXT, opt_b TEXT, opt_c TEXT, opt_d TEXT,
    built_at TEXT
);
CREATE TABLE IF NOT EXISTS recurring_members (
    dedup_key TEXT, region TEXT, year INTEGER, paper TEXT,
    qnum INTEGER, qid INTEGER, question_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_rec_members_key ON recurring_members(dedup_key);
CREATE INDEX IF NOT EXISTS idx_rec_members_region ON recurring_members(region);
CREATE INDEX IF NOT EXISTS idx_rec_order ON recurring_groups(n_regions DESC, year_span DESC);
"""


def rebuild_recurring(con: sqlite3.Connection, max_stem_dup: int = RECUR_MAX_STEM_DUP) -> dict:
    """重算复现题榜。

    口径：同一 dedup_key 出现在 >=2 个不同 region。
    剔除模板假重复：只取 has_img=0、题干不含 [图]、且「同一题干全库出现次数 <= 5」的题，
    再按 dedup_key 分组（图形题通用题干会把不同题误并成一道，必须挡掉）。
    """
    con.executescript(RECUR_SCHEMA)
    con.execute("DELETE FROM recurring_groups")
    con.execute("DELETE FROM recurring_members")

    stem_n = dict(con.execute(
        "SELECT stem, COUNT(*) FROM questions GROUP BY stem").fetchall())
    rows = con.execute(
        "SELECT id,dedup_key,region,year,paper,qnum,qid,module,qtype,stem,answer,explanation,"
        "opt_a,opt_b,opt_c,opt_d FROM questions "
        f"WHERE {RECUR_FILTER}").fetchall()

    groups: dict[str, list] = {}
    for r in rows:
        if stem_n.get(r["stem"], 0) > max_stem_dup:
            continue
        groups.setdefault(r["dedup_key"], []).append(r)

    now = datetime.now().isoformat(timespec="seconds")
    g_rows, m_rows = [], []
    n_groups = n_members = 0
    for key, rs in groups.items():
        regs: dict[str, int] = {}
        for r in rs:
            regs[r["region"]] = regs.get(r["region"], 0) + 1
        if len(regs) < 2:
            continue
        years = [int(r["year"]) for r in rs if r["year"]]
        y0, y1 = (min(years), max(years)) if years else (None, None)
        # 同一 dedup_key 偶有答案不一致，取出现最多的那个
        ans_cnt: dict[str, int] = {}
        for r in rs:
            ans_cnt[r["answer"]] = ans_cnt.get(r["answer"], 0) + 1
        answer = max(ans_cnt, key=lambda k: ans_cnt[k])
        rep = max(rs, key=lambda r: ((r["year"] or 0), r["id"]))
        order = sorted(regs.items(), key=lambda kv: (-kv[1], kv[0]))
        regions = "、".join(f"{k}({v})" if v > 1 else k for k, v in order)
        g_rows.append((key, len(regs), regions, y0, y1,
                       (y1 - y0) if years else 0, len(rs),
                       rep["module"], rep["qtype"], rep["stem"], answer,
                       rep["id"], rep["explanation"],
                       rep["opt_a"], rep["opt_b"], rep["opt_c"], rep["opt_d"], now))
        for r in rs:
            m_rows.append((key, r["region"], r["year"], r["paper"], r["qnum"],
                           r["qid"], r["id"]))
        n_groups += 1
        n_members += len(rs)

    con.executemany(
        "INSERT OR REPLACE INTO recurring_groups (dedup_key,n_regions,regions,year_min,"
        "year_max,year_span,n_rows,module,qtype,stem,answer,rep_id,explanation,"
        "opt_a,opt_b,opt_c,opt_d,built_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        g_rows)
    con.executemany(
        "INSERT INTO recurring_members (dedup_key,region,year,paper,qnum,qid,question_id) "
        "VALUES (?,?,?,?,?,?,?)", m_rows)
    con.commit()
    return {"groups": n_groups, "members": n_members, "built_at": now}


def ensure_recurring(con: sqlite3.Connection) -> dict:
    """旧库兼容：表不存在就建；表空就重算一次（58k 题约几秒）。"""
    con.executescript(RECUR_SCHEMA)
    n = con.execute("SELECT COUNT(*) FROM recurring_groups").fetchone()[0]
    if n == 0:
        return rebuild_recurring(con)
    return {"groups": n, "cached": True}


def list_recurring(con: sqlite3.Connection, module: str | None = None,
                   region: str | None = None, min_regions: int = 2,
                   limit: int = 50, offset: int = 0) -> dict:
    where = ["n_regions>=?"]
    args: list = [max(2, int(min_regions))]
    if module and module != "全部":
        where.append("module=?")
        args.append(module)
    if region and region != "全部":
        where.append("dedup_key IN (SELECT dedup_key FROM recurring_members WHERE region=?)")
        args.append(region)
    w = " AND ".join(where)

    total = con.execute(f"SELECT COUNT(*) FROM recurring_groups WHERE {w}", args).fetchone()[0]
    total_rows = con.execute(
        f"SELECT COALESCE(SUM(n_rows),0) FROM recurring_groups WHERE {w}", args).fetchone()[0]
    rows = con.execute(
        "SELECT dedup_key,n_regions,regions,year_min,year_max,year_span,n_rows,"
        "module,qtype,stem,answer FROM recurring_groups "
        f"WHERE {w} ORDER BY n_regions DESC, year_span DESC, n_rows DESC LIMIT ? OFFSET ?",
        (*args, limit, offset)).fetchall()
    return {"total": total, "total_rows": int(total_rows), "items": [dict(r) for r in rows],
            "limit": limit, "offset": offset}


def recurring_detail(con: sqlite3.Connection, dedup_key: str) -> dict | None:
    row = con.execute("SELECT * FROM recurring_groups WHERE dedup_key=?", (dedup_key,)).fetchone()
    if not row:
        return None
    d = dict(row)
    d["members"] = [dict(r) for r in con.execute(
        "SELECT region,year,paper,qnum,qid,question_id FROM recurring_members "
        "WHERE dedup_key=? ORDER BY year DESC, region", (dedup_key,))]
    return d
