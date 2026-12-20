# -*- coding: utf-8 -*-
"""命题趋势预测：面板构造 + XGBoost（题量回归 / 出现分类）+ 时间切分评估 + 下一年预测。

预测单元 = (地区, 模块, 题型)，回答两个问题：
  1. 这个题型下一年"会不会考" —— XGBoost 二分类，输出概率
  2. 如果考，"大概多少题" —— XGBoost 回归，并与"近三年均值"按 0.35:0.65 混合

滞后特征按"最近 k 次有数据的年份"取，而不是严格 year-1：
某省某年整卷没上传时，不会把 0 当成真实出题量。
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

import config

MODEL_DIR = config.MODEL_DIR          # 默认 ./data，随项目目录走
REG_PATH = MODEL_DIR / "model_reg.json"
CLF_PATH = MODEL_DIR / "model_clf.json"
META_PATH = MODEL_DIR / "model_meta.json"

FEATURES = ["c1", "c2", "c3", "s1", "s2", "s3", "m1", "m2", "m3",
            "mean3", "max3", "sum5", "hist_total", "region_code", "module_code",
            "qtype_code", "year"]

BLEND_W = 0.35   # 回归模型权重；其余给"近三年均值"


# ------------------------------------------------------------------ 面板

def build_panel(con: sqlite3.Connection) -> pd.DataFrame:
    rows = con.execute("""
        SELECT region, module, qtype, year, COUNT(*) AS n
        FROM questions
        WHERE year IS NOT NULL AND region IS NOT NULL
        GROUP BY region, module, qtype, year
    """).fetchall()
    df = pd.DataFrame([dict(r) for r in rows])
    if df.empty:
        return df

    out = []
    for region, g in df.groupby("region"):
        years = sorted(g["year"].unique())
        pairs = g[["module", "qtype"]].drop_duplicates()
        grid = pairs.merge(pd.DataFrame({"year": years}), how="cross")
        grid = grid.merge(g, on=["module", "qtype", "year"], how="left")
        grid["n"] = grid["n"].fillna(0).astype(int)
        grid["region"] = region
        out.append(grid[["region", "module", "qtype", "year", "n"]])
    panel = pd.concat(out, ignore_index=True).rename(columns={"n": "count"})
    return panel


def add_features(panel: pd.DataFrame) -> pd.DataFrame:
    df = panel.sort_values(["region", "module", "qtype", "year"]).reset_index(drop=True)
    key = ["region", "module", "qtype"]

    mod_year = (df.groupby(["region", "module", "year"])["count"].sum()
                .rename("module_total").reset_index())
    df = df.merge(mod_year, on=["region", "module", "year"], how="left")
    df["share"] = np.where(df["module_total"] > 0,
                           df["count"] / df["module_total"].replace(0, np.nan), 0.0)

    g = df.groupby(key)
    for k in (1, 2, 3):
        df[f"c{k}"] = g["count"].shift(k)
        df[f"s{k}"] = g["share"].shift(k)
    df["mean3"] = df[["c1", "c2", "c3"]].mean(axis=1)
    df["max3"] = df[["c1", "c2", "c3"]].max(axis=1)
    df["sum5"] = g["count"].transform(lambda s: s.shift(1).rolling(5, min_periods=1).sum())
    df["hist_total"] = g["count"].transform(lambda s: s.shift(1).cumsum())

    mty = mod_year.sort_values(["region", "module", "year"])
    for k in (1, 2, 3):
        mty[f"m{k}"] = mty.groupby(["region", "module"])["module_total"].shift(k)
    df = df.merge(mty[["region", "module", "year", "m1", "m2", "m3"]],
                  on=["region", "module", "year"], how="left")

    for col, name in (("region", "region_code"), ("module", "module_code"),
                      ("qtype", "qtype_code")):
        df[name] = df[col].astype("category").cat.codes
    return df


def _make_reg():
    from xgboost import XGBRegressor
    return XGBRegressor(n_estimators=500, max_depth=4, learning_rate=0.05,
                        subsample=0.9, colsample_bytree=0.9, min_child_weight=2,
                        reg_lambda=1.0, objective="reg:squarederror",
                        tree_method="hist", random_state=42, n_jobs=4)


def _make_clf():
    from xgboost import XGBClassifier
    return XGBClassifier(n_estimators=400, max_depth=3, learning_rate=0.05,
                         subsample=0.9, colsample_bytree=0.9, reg_lambda=1.0,
                         eval_metric="logloss", random_state=42, n_jobs=4)


def _top3_and_rho(ev: pd.DataFrame, col: str) -> tuple[float | None, float | None]:
    hits, rhos = [], []
    for _, g in ev.groupby(["region", "module"]):
        if g["count"].sum() < 3:
            continue
        a = set(g.sort_values("count", ascending=False).head(3)["qtype"])
        p = set(g.sort_values(col, ascending=False).head(3)["qtype"])
        hits.append(len(a & p) / 3)
        if g[col].nunique() > 1 and g["count"].nunique() > 1:
            rho = spearmanr(g[col], g["count"]).correlation
            if not np.isnan(rho):
                rhos.append(float(rho))
    return (round(float(np.mean(hits)), 3) if hits else None,
            round(float(np.mean(rhos)), 3) if rhos else None)


# ------------------------------------------------------------------ 训练

def train(con: sqlite3.Connection, train_until: int | None = None,
          test_years: tuple[int, ...] | None = None) -> dict:
    """默认按题库里的年份动态切分：最后 1–2 个可用年度留作测试。

    可用年度 >=4 个时留最后 2 年；否则留最后 1 年。不写死年份，换一套题库也能训。
    """
    from sklearn.metrics import roc_auc_score

    panel = build_panel(con)
    if panel.empty:
        return {"error": "题库为空，先导入题目"}

    df = add_features(panel)
    usable = df.dropna(subset=["c1", "c2", "c3"]).copy()
    if usable.empty:
        return {"error": "年份跨度不足：至少需要 4 个年度才能训练"}
    usable["appear"] = (usable["count"] > 0).astype(int)

    years = sorted(int(y) for y in usable["year"].unique())
    if test_years is None:
        test_years = tuple(years[-2:] if len(years) >= 4 else years[-1:])
    if train_until is None:
        train_until = min(test_years) - 1

    tr = usable[usable["year"] <= train_until]
    te = usable[usable["year"].isin(test_years)].copy()
    if len(tr) < 100 or te.empty:
        return {"error": f"样本不足：训练 {len(tr)} 行 / 测试 {len(te)} 行。"
                         f"需要至少 5 个年度、100 行以上（最后 1–2 年留作验证），多传几年卷再试。"}

    reg = _make_reg()
    reg.fit(tr[FEATURES], tr["count"])

    # 训练集里题型要么年年考、要么从不考 → 分类器无类别可分，退化为常数概率
    if tr["appear"].nunique() < 2:
        clf = None
        clf_constant: float | None = float(tr["appear"].iloc[0])
        te["p_appear"] = clf_constant
    else:
        clf = _make_clf()
        clf.fit(tr[FEATURES], tr["appear"])
        clf_constant = None
        te["p_appear"] = clf.predict_proba(te[FEATURES])[:, 1]

    reg_pred = np.clip(reg.predict(te[FEATURES]), 0, None)
    te["pred_reg"] = reg_pred
    te["pred_base"] = te["mean3"].fillna(0).values
    te["pred_blend"] = BLEND_W * te["pred_reg"] + (1 - BLEND_W) * te["pred_base"]

    def _mae(a, b):
        return round(float(np.mean(np.abs(np.asarray(a) - np.asarray(b)))), 3)

    base_hit, base_rho = _top3_and_rho(te, "pred_base")
    blend_hit, blend_rho = _top3_and_rho(te, "pred_blend")

    rule_score = (te["c1"].fillna(0) > 0).astype(float)
    both = te["appear"].nunique() == 2          # 测试集只有一类时 AUC 无定义
    metrics = {
        "trained_at": datetime.now().isoformat(timespec="seconds"),
        "train_rows": int(len(tr)), "test_rows": int(len(te)),
        "train_years": [int(usable["year"].min()), int(train_until)],
        "test_years": list(test_years),
        "blend_weight": BLEND_W,
        "reg_mae": _mae(te["pred_reg"], te["count"]),
        "blend_mae": _mae(te["pred_blend"], te["count"]),
        "baseline_mae": _mae(te["pred_base"], te["count"]),
        "blend_mae_rounded": _mae(te["pred_blend"].round(), te["count"]),
        "blend_top3_hit": blend_hit, "baseline_top3_hit": base_hit,
        "blend_spearman": blend_rho, "baseline_spearman": base_rho,
        "appear_auc": round(float(roc_auc_score(te["appear"], te["p_appear"])), 4) if both else None,
        "appear_auc_rule": round(float(roc_auc_score(te["appear"], rule_score)), 4) if both else None,
        "appear_rate": round(float(usable["appear"].mean()), 3),
        "clf_constant": clf_constant,
        "feature_importance": dict(sorted(
            zip(FEATURES, [round(float(v), 4) for v in reg.feature_importances_]),
            key=lambda kv: -kv[1])),
    }

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    reg.save_model(str(REG_PATH))
    if clf is not None:
        clf.save_model(str(CLF_PATH))
    elif CLF_PATH.exists():
        CLF_PATH.unlink()                       # 清掉旧分类器，避免和这份 meta 对不上
    META_PATH.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    return metrics


# ------------------------------------------------------------------ 预测

def _load_models():
    from xgboost import XGBClassifier, XGBRegressor

    if not REG_PATH.exists():
        return None, None
    reg = XGBRegressor(); reg.load_model(str(REG_PATH))
    if not CLF_PATH.exists():                 # 出现概率是常数时没有分类器文件
        return reg, None
    clf = XGBClassifier(); clf.load_model(str(CLF_PATH))
    return reg, clf


def coverage_warning(con: sqlite3.Connection, region: str) -> str | None:
    rows = con.execute("""SELECT year, COUNT(*) n FROM questions
                          WHERE region=? AND year IS NOT NULL GROUP BY year""", (region,)).fetchall()
    if not rows:
        return None
    counts = {int(r["year"]): r["n"] for r in rows}
    latest = max(counts)
    med = float(np.median(list(counts.values())))
    if med and counts[latest] < med * 0.6:
        return f"{region} {latest} 年只入库 {counts[latest]} 题（历年中位数 {int(med)} 题），可能还没传全，预测会偏低。"
    return None


def predict_next(con: sqlite3.Connection, region: str, target_year: int) -> dict:
    reg, clf = _load_models()
    if reg is None:
        return {"error": "模型还没训练，先点「重新训练模型」"}
    metrics = json.loads(META_PATH.read_text(encoding="utf-8")) if META_PATH.exists() else {}

    panel = build_panel(con)
    if panel.empty:
        return {"error": "题库为空，先导入题目"}

    base = panel[panel["region"] == region]
    if base.empty:
        return {"error": f"题库里没有「{region}」的题目"}

    # 目标年份通常还没有数据：补一行占位，让滞后特征取到最近的真实年份
    pairs = base[["module", "qtype"]].drop_duplicates()
    panel = panel[~((panel["region"] == region) & (panel["year"] == target_year))]
    future = pairs.assign(region=region, year=target_year, count=0)
    panel = pd.concat([panel, future[panel.columns]], ignore_index=True)

    df = add_features(panel)
    sub = df[(df["region"] == region) & (df["year"] == target_year)].dropna(subset=["c1"])
    if sub.empty:
        latest = df[(df["region"] == region) & (df["year"] < target_year)]["year"].max()
        return {"error": f"{region} 最近的数据是 {int(latest) if pd.notna(latest) else '未知'} 年，"
                         f"不足以推算 {target_year} 年"}

    sub = sub.copy()
    sub["pred_reg"] = np.clip(reg.predict(sub[FEATURES]), 0, None)
    sub["pred_count"] = BLEND_W * sub["pred_reg"] + (1 - BLEND_W) * sub["mean3"].fillna(0)
    if clf is not None:
        sub["p_appear"] = clf.predict_proba(sub[FEATURES])[:, 1]
    else:
        c = metrics.get("clf_constant")
        sub["p_appear"] = 0.5 if c is None else float(c)

    total = float(sub["pred_count"].sum())
    sub["pred_share"] = sub["pred_count"] / total if total else 0.0

    def _i(v) -> int:
        """NaN / None / 非数字统一当 0，避免新出现的题型把预测打断。"""
        try:
            if v is None or (isinstance(v, float) and v != v) or pd.isna(v):
                return 0
            return int(v)
        except (TypeError, ValueError):
            return 0

    def _trend(c3, c2, c1) -> str:
        """趋势看最近三年的实际变化，而不是看模型输出（模型≈均值时会被抹平）。"""
        c3, c2, c1 = _i(c3), _i(c2), _i(c1)
        if c3 == 0 and c2 == 0 and c1 == 0:
            return "冷门"
        if c3 == 0 and c1 > 0:
            return "新增"
        base = c3 if c3 > 0 else max(c2, 1)
        r = (c1 - base) / base
        if r >= 0.25:
            return "上升"
        if r <= -0.25:
            return "下降"
        return "持平"

    items = []
    for _, r in sub.iterrows():
        items.append({
            "module": r["module"], "qtype": r["qtype"],
            "pred_count": round(float(r["pred_count"]), 2),
            "pred_count_int": int(round(float(r["pred_count"]))),
            "pred_share": round(float(r["pred_share"]), 4),
            "p_appear": round(float(r["p_appear"]), 3),
            "last_year": _i(r["c1"]),
            "mean3": round(float(r["mean3"]), 2) if pd.notna(r["mean3"]) else 0.0,
            "trend": _trend(r["c3"], r["c2"], r["c1"]),
            "history": [_i(r["c3"]), _i(r["c2"]), _i(r["c1"])],
        })
    items.sort(key=lambda d: (-d["pred_count"]))

    by_module: dict[str, float] = {}
    for it in items:
        by_module[it["module"]] = by_module.get(it["module"], 0) + it["pred_count"]

    return {
        "region": region, "target_year": target_year,
        "total_pred": round(total, 1),
        "by_module": {k: round(v, 1) for k, v in sorted(by_module.items(), key=lambda kv: -kv[1])},
        "items": items, "metrics": metrics,
        "warning": coverage_warning(con, region),
    }


def suggest_allocation(result: dict, total_questions: int | None = None) -> dict:
    """预测题量 -> 组卷配额（最大余数法，总数严格等于目标题量）。"""
    items = [it for it in result.get("items", []) if it["pred_count"] > 0]
    if not items:
        return {}
    total = total_questions or int(round(result.get("total_pred", 0) or 0))
    total = max(total, len(items))
    s = sum(it["pred_count"] for it in items)
    fracs = [it["pred_count"] / s * total for it in items]
    alloc = {i: max(1, int(f)) for i, f in enumerate(fracs)}
    diff = total - sum(alloc.values())
    order = sorted(range(len(items)), key=lambda i: -(fracs[i] - int(fracs[i])))
    step = 0
    while diff != 0 and order and step < 10000:
        i = order[step % len(order)]
        if diff > 0:
            alloc[i] += 1; diff -= 1
        elif alloc[i] > 1:
            alloc[i] -= 1; diff += 1
        step += 1

    out: dict[str, dict[str, int]] = {}
    for i, n in alloc.items():
        it = items[i]
        out.setdefault(it["module"], {})[it["qtype"]] = n
    return out
