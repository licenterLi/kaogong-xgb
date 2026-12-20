# -*- coding: utf-8 -*-
"""行测命题趋势预测系统 —— Flask 应用。

启动：在项目目录下 `python app.py`（端口被占用会自动往后顺延并打印真实地址）
打开：默认 http://127.0.0.1:5000
"""
from __future__ import annotations

import csv
import html
import io
import json
import socket
import threading
import webbrowser
from datetime import datetime
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_file

import config
import db
import parser as QP
import predict as P

BASE = config.ROOT
OUT = config.OUTPUT_DIR
config.ensure_dirs()

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024 * 1024
app.json.sort_keys = False          # 保留后端按热度排好的键顺序
app.jinja_env.auto_reload = True

VERSION = "1.1.0"                   # 页面脚注与 /healthz 都会显示，方便别人报 bug 时对上版本

_con = db.connect()
db.init_db(_con)
db.ensure_recurring(_con)      # 复现题榜：旧库没有表时建表并算一次（约几秒）
_lock = threading.Lock()
_cache: dict[tuple, dict] = {}


# ------------------------------------------------------------------ 页面

@app.get("/")
def index():
    return render_template("index.html")


@app.get("/healthz")
def healthz():
    """部署自检：库里有多少题、模型在不在、数据目录在哪。"""
    with _lock:
        total = _con.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
        regions = _con.execute("SELECT COUNT(DISTINCT region) FROM questions").fetchone()[0]
    return jsonify({
        "ok": True,
        "questions": total,
        "regions": regions,
        "model_trained": P.REG_PATH.exists(),
        "db_path": str(config.DB_PATH),
        "data_dir": str(config.DATA_DIR),
        "version": VERSION,
    })


# ------------------------------------------------------------------ 数据

@app.get("/api/overview")
def api_overview():
    with _lock:
        ov = db.overview(_con)
        ov["region_list"] = db.regions(_con)
    meta = json.loads(P.META_PATH.read_text(encoding="utf-8")) if P.META_PATH.exists() else None
    ov["model"] = meta
    return jsonify(ov)


@app.get("/api/matrix")
def api_matrix():
    region = request.args.get("region", "全部")
    module = request.args.get("module", "全部")
    with _lock:
        t = db.type_year_matrix(_con, region, module)
        m = db.module_year_matrix(_con, region)
        ov = db.overview(_con)
    return jsonify({"type_year": t, "module_year": m,
                    "modules": list(ov["modules"].keys())})


@app.post("/api/upload")
def api_upload():
    files = request.files.getlist("files")
    text = (request.form.get("text") or "").strip()
    default_region = request.form.get("region") or "未标注"
    default_year = request.form.get("year") or ""
    default_module = request.form.get("module") or "未分类"

    batches = []
    if text:
        rows = QP.parse_plain_text(text, paper=request.form.get("paper") or "粘贴导入")
        for r in rows:
            if r["region"] in ("未标注", "", None):
                r["region"] = default_region
            if not r["year"] and default_year:
                r["year"] = int(default_year)
            if r["module"] == "未分类":
                r["module"] = default_module
        batches.append((f"粘贴文本 {datetime.now():%m-%d %H:%M}", rows))

    for f in files:
        if not f.filename:
            continue
        try:
            rows = QP.parse_any(f.read(), f.filename)
        except Exception as e:  # noqa: BLE001
            batches.append((f.filename, [{"_error": f"{type(e).__name__}: {e}"}]))
            continue
        for r in rows:
            if r["region"] in ("未标注", "", None) and default_region != "未标注":
                r["region"] = default_region
            if not r["year"] and default_year:
                r["year"] = int(default_year)
            if r["module"] == "未分类" and default_module != "未分类":
                r["module"] = default_module
        batches.append((f.filename, rows))

    result = []
    with _lock:
        for name, rows in batches:
            if rows and "_error" in rows[0]:
                result.append({"file": name, "error": rows[0]["_error"]})
                continue
            if not rows:
                result.append({"file": name, "error": "没解析出题目（检查格式）"})
                continue
            r = db.insert_questions(_con, rows, filename=name)
            result.append({"file": name, **r})
        ov = db.overview(_con)
    _cache.clear()
    return jsonify({"ok": True, "batches": result, "overview": {
        "total": ov["total"], "unique": ov["unique"], "papers": ov["papers"],
        "year_max": ov["year_max"]}})


@app.get("/api/questions")
def api_questions():
    with _lock:
        res = db.list_questions(
            _con,
            page=int(request.args.get("page", 1)),
            size=int(request.args.get("size", 10)),
            region=request.args.get("region"),
            module=request.args.get("module"),
            qtype=request.args.get("qtype"),
            year=int(request.args["year"]) if request.args.get("year") else None,
            keyword=request.args.get("keyword"),
        )
    return jsonify(res)


# ------------------------------------------------------------------ 模型

@app.post("/api/train")
def api_train():
    with _lock:
        m = P.train(_con)
    _cache.clear()
    return jsonify(m)


@app.get("/api/predict")
def api_predict():
    region = request.args.get("region", "国考")
    year = int(request.args.get("year", 2027))
    key = (region, year)
    if key in _cache:
        return jsonify(_cache[key])
    with _lock:
        res = P.predict_next(_con, region, year)
    if "error" not in res:
        _cache[key] = res
    return jsonify(res)


@app.post("/api/paper")
def api_paper():
    data = request.get_json(force=True)
    region = data.get("region", "国考")
    year = int(data.get("year", 2027))
    total = int(data.get("total") or 0)
    year_from = int(data.get("year_from") or 0) or None

    res = _cache.get((region, year))
    if res is None:
        with _lock:
            res = P.predict_next(_con, region, year)
    if "error" in res:
        return jsonify(res), 400

    alloc = P.suggest_allocation(res, total or None)
    with _lock:
        picked = db.sample_questions(_con, alloc, region_pref=region, year_from=year_from,
                                     seed=year)
        if not picked and year_from:
            # 年份过滤太严导致抽不到题，放宽后再试一次
            picked = db.sample_questions(_con, alloc, region_pref=region, year_from=None,
                                         seed=year)
    if not picked:
        return jsonify({"ok": False,
                        "error": "这个地区/年份在题库里抽不到题（可能是题库里还没有该地区的题）。"
                                 "把「只抽哪年及以后」调小，或先用 后台上传.py 补几套卷再试。"}), 400
    md = build_paper_markdown(res, alloc, picked, region, year)
    path = OUT / f"{year}年{region}预测卷.md"
    path.write_text(md, encoding="utf-8")
    return jsonify({"ok": True, "count": len(picked), "alloc": alloc,
                    "path": str(path), "markdown": md})


@app.get("/api/answers")
def api_answers():
    """答案分布：每个模块 / 每个题型，正确选项 A/B/C/D 各占多少，蒙哪个更划算。

    level=module（默认）与 level=qtype 返回同一份 payload，只是标记当前维度，
    两个维度都带上，前端切换不用二次请求。
    """
    region = request.args.get("region", "全部")
    year_from = int(request.args.get("year_from") or 0) or None
    level = request.args.get("level", "module")
    if level not in ("module", "qtype"):
        level = "module"

    with _lock:
        st = db.answer_stats(_con, region if region != "全部" else None, year_from)

    base = 25.0  # 四个选项平均时的蒙对率

    def pack(counts: dict) -> dict:
        n = sum(counts.values())
        if not n:
            return {"n": 0, "counts": counts, "pct": {k: 0.0 for k in db.LETTERS},
                    "best": "—", "delta_pp": 0.0, "gain40": 0.0, "warn": "没有数据"}
        pct = {k: counts[k] / n * 100 for k in db.LETTERS}
        best = max(db.LETTERS, key=lambda k: counts[k])
        delta = pct[best] - base
        warn = ""
        if n < 200:
            warn = f"样本只有 {n} 题，波动大，别当成规律"
        elif delta < 1.0:
            warn = "四个选项几乎均等，蒙哪个都差不多"
        return {"n": n, "counts": counts,
                "pct": {k: round(v, 1) for k, v in pct.items()},
                "best": best, "delta_pp": round(delta, 1),
                "gain40": round(40 * delta / 100, 1), "warn": warn}

    def pack_qtype(item: dict) -> dict:
        """题型级：n<200 提示样本偏少；n<50 只给分布不给建议。"""
        counts = item["counts"]
        n = sum(counts.values())
        if not n:
            return {"module": item["module"], "qtype": item["qtype"], "n": 0,
                    "counts": counts, "pct": {k: 0.0 for k in db.LETTERS},
                    "best": "—", "delta_pp": None, "suggest": False, "warn": "没有数据"}
        pct = {k: counts[k] / n * 100 for k in db.LETTERS}
        best = max(db.LETTERS, key=lambda k: counts[k])
        delta = pct[best] - base
        if n < 50:
            return {"module": item["module"], "qtype": item["qtype"], "n": n,
                    "counts": counts, "pct": {k: round(v, 1) for k, v in pct.items()},
                    "best": "—", "delta_pp": None, "suggest": False,
                    "warn": f"只有 {n} 题（<50），只看分布，不给建议"}
        warn = ""
        if n < 200:
            warn = f"样本偏少（{n} 题），波动大"
        elif delta < 1.0:
            warn = "四个选项几乎均等，蒙哪个都差不多"
        return {"module": item["module"], "qtype": item["qtype"], "n": n,
                "counts": counts, "pct": {k: round(v, 1) for k, v in pct.items()},
                "best": best, "delta_pp": round(delta, 1), "suggest": True, "warn": warn}

    overall = pack(st["overall"])
    modules = [{"module": m["module"], **pack(m["counts"])} for m in st["modules"]]
    qtypes = [pack_qtype(t) for t in st["qtypes"]]

    cells = {}
    for reg in st["regions"]:
        if not reg:
            continue
        row = {}
        for m in db.MODULES:
            c = st["cells"].get(f"{reg}||{m}")
            row[m] = pack(c) if c else {"n": 0, "best": "—", "delta_pp": 0,
                                        "pct": {k: 0 for k in db.LETTERS},
                                        "warn": "无数据"}
        cells[reg] = row

    return jsonify({
        "ok": True, "level": level,
        "region": st["region"], "year_from": st["year_from"],
        "total_n": st["total_n"], "baseline": base,
        "overall": overall, "modules": modules, "qtypes": qtypes,
        "regions": st["regions"], "mods": db.MODULES, "cells": cells,
    })


@app.get("/api/answers.csv")
def api_answers_csv():
    """下载分布表（Excel 可直接打开，带 BOM）。level=qtype 出题型级版本。"""
    region = request.args.get("region", "全部")
    year_from = int(request.args.get("year_from") or 0) or None
    level = request.args.get("level", "module")
    with _lock:
        st = db.answer_stats(_con, region if region != "全部" else None, year_from)

    buf = io.StringIO()
    w = csv.writer(buf)

    def line(reg: str, mod: str, counts: dict, label: str | None = None):
        n = sum(counts.values())
        if not n:
            w.writerow([reg, label or mod, 0, "", "", "", "", "", "", "无数据"])
            return
        pct = {k: counts[k] / n * 100 for k in db.LETTERS}
        best = max(db.LETTERS, key=lambda k: counts[k])
        delta = pct[best] - 25
        if n < 50:
            w.writerow([reg, label or mod, n] + [f"{pct[k]:.1f}" for k in db.LETTERS]
                       + ["—", "", f"只有 {n} 题（<50），只看分布"])
            return
        note = "样本偏少" if n < 200 else ("几乎均等" if delta < 1 else "")
        w.writerow([reg, label or mod, n] + [f"{pct[k]:.1f}" for k in db.LETTERS]
                   + [best, f"{delta:+.1f}", note])

    if level == "qtype":
        w.writerow(["模块", "题型", "样本数", "A%", "B%", "C%", "D%", "建议蒙",
                    "偏差(百分点)", "提示"])
        for t in st["qtypes"]:
            line(t["module"], t["qtype"], t["counts"], t["qtype"])
        name = "行测答案分布_题型.csv"
    else:
        w.writerow(["地区", "模块", "样本数", "A%", "B%", "C%", "D%", "建议蒙",
                    "偏差(百分点)", "提示"])
        line("全部地区", "合计", st["overall"])
        for item in st["modules"]:
            line("全部地区", item["module"], item["counts"])
        for reg in st["regions"]:
            if not reg:
                continue
            for m in db.MODULES:
                c = st["cells"].get(f"{reg}||{m}")
                if c:
                    line(reg, m, c)
        name = "行测答案分布.csv"

    data = "\ufeff" + buf.getvalue()     # BOM，Excel 打开不乱码
    return send_file(io.BytesIO(data.encode("utf-8")), mimetype="text/csv; charset=utf-8",
                     as_attachment=True, download_name=name)


@app.get("/api/quiz")
def api_quiz():
    """抽一套练习题。前端本地判分，所以把 answer 与 explanation 一起下发。

    参数：region / module / scope(all|recent3|recurring) / n / ids（错题本只刷错题）
    """
    region = request.args.get("region", "全部")
    module = request.args.get("module", "全部")
    scope = request.args.get("scope", "all")
    if scope not in ("all", "recent3", "recurring"):
        scope = "all"
    try:
        n = int(request.args.get("n", 20))
    except ValueError:
        n = 20
    n = max(1, min(100, n))

    ids = None
    raw_ids = request.args.get("ids", "")
    if raw_ids:
        ids = [int(x) for x in raw_ids.split(",") if x.strip().isdigit()][:200]

    qtype = (request.args.get("qtype") or "").strip() or None

    with _lock:
        res = db.quiz_sample(_con, region, module, scope, n, ids, qtype)

    items = []
    for q in res["items"]:
        items.append({
            "id": q["id"], "module": q["module"], "paper": q["paper"],
            "region": q["region"], "year": q["year"], "qnum": q["qnum"],
            "qtype": q["qtype"], "stem": q["stem"],
            "opt_a": q["opt_a"], "opt_b": q["opt_b"],
            "opt_c": q["opt_c"], "opt_d": q["opt_d"],
            "answer": q["answer"], "explanation": q["explanation"],
        })
    return jsonify({"ok": True, "count": len(items), "items": items,
                    "pool": res.get("pool"), "short": res.get("short", False),
                    "scope": res.get("scope"), "region": region, "module": module, "n": n,
                    "year_from": db.recent_year_from(_con) if scope == "recent3" else None})


@app.get("/api/recurring")
def api_recurring():
    """跨省高频复现题榜：同一 dedup_key 出现在 >=2 个不同地区（已剔除模板假重复）。

    可选 dedup_key=xxx 取单组详情（含全部出处）。
    """
    key = request.args.get("dedup_key")
    if key:
        with _lock:
            d = db.recurring_detail(_con, key)
        if not d:
            return jsonify({"ok": False, "error": "没找到这组题"}), 404
        return jsonify({"ok": True, "total": 1, "total_rows": d["n_rows"], "items": [d]})

    module = request.args.get("module", "全部")
    region = request.args.get("region", "全部")
    try:
        min_regions = int(request.args.get("min_regions", 2))
        limit = int(request.args.get("limit", 50))
        offset = int(request.args.get("offset", 0))
    except ValueError:
        min_regions, limit, offset = 2, 50, 0
    limit = max(1, min(200, limit))
    offset = max(0, offset)

    with _lock:
        if request.args.get("rebuild"):
            db.rebuild_recurring(_con)
        res = db.list_recurring(_con, module, region, min_regions, limit, offset)
    return jsonify({"ok": True, **res, "min_regions": min_regions,
                    "module": module, "region": region})



@app.get("/api/report")
def api_report():
    region = request.args.get("region", "国考")
    year = int(request.args.get("year", 2027))
    res = _cache.get((region, year))
    if res is None:
        with _lock:
            res = P.predict_next(_con, region, year)
    if "error" in res:
        return res["error"], 400
    page = build_report_html(res)
    path = OUT / f"{year}年{region}命题预测报告.html"
    path.write_text(page, encoding="utf-8")
    return send_file(io.BytesIO(page.encode("utf-8")), mimetype="text/html",
                     as_attachment=True, download_name=path.name)


# ------------------------------------------------------------------ 导出

def _svg_bars(items: list[tuple[str, float]], width=720, bar=26, color="#2f6fed") -> str:
    if not items:
        return ""
    top = max(v for _, v in items) or 1
    h = len(items) * (bar + 10) + 20
    parts = [f'<svg viewBox="0 0 {width} {h}" xmlns="http://www.w3.org/2000/svg" font-size="13">']
    for i, (label, v) in enumerate(items):
        y = 10 + i * (bar + 10)
        w = max(2, (v / top) * (width - 260))
        parts.append(f'<text x="0" y="{y + 18}" fill="#333">{html.escape(label)}</text>')
        parts.append(f'<rect x="150" y="{y}" width="{w:.1f}" height="{bar}" rx="4" fill="{color}" opacity="0.85"/>')
        parts.append(f'<text x="{150 + w + 8:.1f}" y="{y + 18}" fill="#555">{v:g}</text>')
    parts.append("</svg>")
    return "".join(parts)


def build_report_html(res: dict) -> str:
    m = res.get("metrics") or {}
    rows = "".join(
        f"<tr><td>{html.escape(it['module'])}</td><td>{html.escape(it['qtype'])}</td>"
        f"<td class=n>{it['pred_count_int']}</td><td class=n>{it['p_appear']*100:.0f}%</td>"
        f"<td class=n>{it['pred_share']*100:.1f}%</td>"
        f"<td class=n>{it['history'][0]} / {it['history'][1]} / {it['history'][2]}</td>"
        f"<td class=n>{it['trend']}</td></tr>"
        for it in res["items"])
    bars = _svg_bars([(f"{it['module']}·{it['qtype']}", it["pred_count"])
                      for it in res["items"][:18]])
    warn = f'<p class="warn">⚠ {html.escape(res["warning"])}</p>' if res.get("warning") else ""
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<title>{res['target_year']} 年{html.escape(res['region'])}命题预测报告</title>
<style>
 body{{font-family:-apple-system,"Microsoft YaHei",sans-serif;max-width:900px;margin:40px auto;padding:0 20px;color:#222;line-height:1.7}}
 h1{{font-size:26px;margin-bottom:4px}} h2{{font-size:19px;margin-top:32px;border-left:4px solid #2f6fed;padding-left:10px}}
 table{{border-collapse:collapse;width:100%;font-size:14px}} th,td{{border-bottom:1px solid #e6e8eb;padding:7px 8px;text-align:left}}
 th{{background:#f6f8fb;font-weight:600}} td.n{{text-align:right;font-variant-numeric:tabular-nums}}
 .meta{{color:#666;font-size:14px}} .warn{{background:#fff7e6;border-left:3px solid #f0a020;padding:10px 12px}}
 .kpi{{display:flex;gap:24px;flex-wrap:wrap;margin:16px 0}} .kpi div{{background:#f6f8fb;border-radius:8px;padding:10px 16px;min-width:150px}}
 .kpi b{{display:block;font-size:22px}} .note{{color:#666;font-size:13px}}
</style>
<h1>{res['target_year']} 年 {html.escape(res['region'])} 行测命题预测</h1>
<p class="meta">生成时间 {datetime.now():%Y-%m-%d %H:%M}　预测总题量 {res['total_pred']} 题　
地区 {html.escape(res['region'])}　基于题库历史频次趋势（非原题预测）</p>
{warn}
<div class="kpi">
  <div><span class=note>出现概率 AUC</span><b>{m.get('appear_auc') if m.get('appear_auc') is not None else '—'}</b><span class=note>规则基线 {m.get('appear_auc_rule') if m.get('appear_auc_rule') is not None else '—'}</span></div>
  <div><span class=note>题量 MAE</span><b>{m.get('blend_mae_rounded','—')}</b><span class=note>均值基线 {m.get('baseline_mae','—')}</span></div>
  <div><span class=note>Top3 命中</span><b>{m.get('blend_top3_hit','—')}</b><span class=note>均值基线 {m.get('baseline_top3_hit','—')}</span></div>
</div>
<h2>模块分布（预测）</h2>
{_svg_bars([(k, v) for k, v in res['by_module'].items()], color="#1f9d6b")}
<h2>题型热度 Top 18</h2>
{bars}
<h2>完整预测表</h2>
<table><tr><th>模块</th><th>题型</th><th>预计题量</th><th>出现概率</th><th>占比</th><th>前3年题量</th><th>趋势</th></tr>{rows}</table>
<h2>方法说明</h2>
<p class="note">
预测单元为「地区 × 模块 × 题型」。特征包括最近 3 次有数据年份的题量、占模块比重、模块总题量，以及地区/模块/题型的类别编码；
题量用 XGBoost 回归（与近三年均值按 {m.get('blend_weight','0.35')}:{round(1-float(m.get('blend_weight',0.35)),2)} 混合），
是否出现用 XGBoost 二分类。评估采用时间切分：训练 ≤{m.get('train_years',['?','?'])[1]} 年，测试 {m.get('test_years',[])} 年。
滞后特征按「最近 k 次有数据年份」取，某年整卷未入库不会被当成 0 题。
</p>
<p class="note"><b>能力边界：</b>本报告预测的是「考什么、考多少」，不能预测具体题目或具体考点内容；
题量预测的误差约为 ±{m.get('blend_mae_rounded','2')} 题，越冷门的题型越不准。数据越多（尤其每年新卷）越稳。</p>
</html>"""


def build_paper_markdown(res: dict, alloc: dict, picked: list[dict],
                         region: str, year: int) -> str:
    lines = [f"# {year} 年{region}行测预测卷", "",
             f"> 依 {res['target_year']} 年命题趋势生成　共 {len(picked)} 题　"
             f"生成时间 {datetime.now():%Y-%m-%d %H:%M}", "",
             "> 说明：按「地区×模块×题型」的历史频次预测配额，再从题库按题型抽样（近年优先、题目不重复）。"
             "这是**题型结构预测**，不是原题押题。", ""]
    idx = 0
    answers: list[str] = []
    for module, types in alloc.items():
        lines += [f"## {module}", ""]
        for qtype, n in types.items():
            for q in [p for p in picked if p["module"] == module and p["qtype"] == qtype]:
                idx += 1
                lines.append(f"**{idx}.**（{module}·{qtype}）{q['stem']}")
                lines.append("")
                for letter in "abcd":
                    txt = q.get(f"opt_{letter}")
                    if txt:
                        lines.append(f"- {letter.upper()}. {txt}")
                lines.append("")
                answers.append(f"**{idx}.** {q.get('answer') or '—'}")
        lines.append("")
    lines += ["---", "", "## 参考答案", "", "　".join(answers), ""]
    return "\n".join(lines)


def _port_taken(host: str, port: int) -> bool:
    """端口被占用就返回 True。

    不用 bind 探测：Windows 上 SO_REUSEADDR 允许重复绑定，会把"已占用"误判成"空闲"。
    改成试探性 connect——连得上就说明有人在听。
    """
    probe = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.4)
        return s.connect_ex((probe, port)) == 0


def _pick_port(host: str, port: int, tries: int = 20) -> int:
    """端口被占用时自动往后找，别人机器上开着别的东西也不会一启动就失败。"""
    for p in range(port, port + tries):
        if not _port_taken(host, p):
            return p
    raise SystemExit(f"[错误] {host}:{port} 起连续 {tries} 个端口都被占用，"
                     f"用 KAOGONG_PORT=5432 或 python app.py --port 5432 换一个。")


def serve(host: str | None = None, port: int | None = None,
          open_browser: bool | None = None) -> None:
    host = host or config.SERVER["host"]
    port = int(port or config.SERVER["port"])
    if open_browser is None:
        open_browser = config.SERVER["open_browser"]

    real_port = _pick_port(host, port)
    shown_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    url = f"http://{shown_host}:{real_port}"

    with _lock:
        total = _con.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
    print(config.describe())
    print(f"题库　　：{total} 题" + ("　（空库：把卷子丢进 待上传\\ 后运行 后台上传.py）" if not total else ""))
    print(f"服务　　：{url}    Ctrl+C 停止")
    if real_port != port:
        print(f"　　　　　（{port} 被占用，已自动改用 {real_port}）")

    if open_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    app.run(host=host, port=real_port, debug=False, threaded=True, use_reloader=False)


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="行测题库工作台（本地 Flask 服务）")
    ap.add_argument("--host", default=None, help="监听地址，默认 127.0.0.1；想局域网访问用 0.0.0.0")
    ap.add_argument("--port", type=int, default=None, help="端口，默认 5000，被占用会自动顺延")
    ap.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    args = ap.parse_args()
    serve(host=args.host, port=args.port,
          open_browser=(False if args.no_browser else None))
