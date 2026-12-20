# -*- coding: utf-8 -*-
"""① 检查各省年份数据完整性 ② 试"是否会出现"分类器是否有价值。"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

sys.path.insert(0, str(Path(__file__).parent))
import db
import predict as P


def main():
    con = db.connect()
    ov = db.overview(con)
    print("年份总量:", ov["years"])

    rows = con.execute("""SELECT region, year, COUNT(*) n, COUNT(DISTINCT paper) p
                          FROM questions WHERE year IS NOT NULL GROUP BY region, year""").fetchall()
    d = pd.DataFrame([dict(r) for r in rows])
    piv = d.pivot(index="region", columns="year", values="n").fillna(0).astype(int)
    print("\n各地区逐年题量（节选 2022-2026）")
    print(piv[[c for c in piv.columns if c >= 2022]].to_string())

    med = piv.median(axis=1)
    last = piv.max(axis=1)
    ratio = (last / med.replace(0, np.nan)).round(2)
    print("\n最新年/中位数 比值（<0.6 视为可能没传全）:")
    print(ratio.sort_values().head(12).to_string())

    # ---- 出现概率分类器 ----
    panel = P.build_panel(con)
    df = P.add_features(panel)
    usable = df.dropna(subset=["c1", "c2", "c3"]).copy()
    usable["appear"] = (usable["count"] > 0).astype(int)
    tr = usable[usable["year"] <= 2024]
    te = usable[usable["year"].isin([2025, 2026])].copy()
    print(f"\n出现率 train={tr['appear'].mean():.3f} test={te['appear'].mean():.3f}"
          f"  n={len(tr)}/{len(te)}")

    from xgboost import XGBClassifier
    clf = XGBClassifier(n_estimators=400, max_depth=3, learning_rate=0.05,
                        subsample=0.9, colsample_bytree=0.9, reg_lambda=1.0,
                        eval_metric="logloss", random_state=42, n_jobs=4,
                        scale_pos_weight=1.0)
    clf.fit(tr[P.FEATURES], tr["appear"])
    te["p_appear"] = clf.predict_proba(te[P.FEATURES])[:, 1]
    baseline = (te["c1"].fillna(0) > 0).astype(float)

    print("AUC(XGB 出现分类) =", round(roc_auc_score(te["appear"], te["p_appear"]), 4))
    print("AUC(去年出现=今年出现) =", round(roc_auc_score(te["appear"], baseline), 4))

    # 期望题量 = P * E[count|appear]，与混合方案比 top3
    from scipy.stats import spearmanr
    te["exp_count"] = te["p_appear"] * np.maximum(te["mean3"], 0.5)
    for col in ["exp_count", "mean3"]:
        hits, rhos = [], []
        for (r, m), g in te.groupby(["region", "module"]):
            if g["count"].sum() < 3:
                continue
            a = set(g.sort_values("count", ascending=False).head(3)["qtype"])
            p = set(g.sort_values(col, ascending=False).head(3)["qtype"])
            hits.append(len(a & p) / 3)
            if g[col].nunique() > 1 and g["count"].nunique() > 1:
                rho = spearmanr(g[col], g["count"]).correlation
                if not np.isnan(rho):
                    rhos.append(rho)
        print(f"  {col}: Top3命中 {np.mean(hits):.3f}  Spearman {np.mean(rhos):.3f}")


if __name__ == "__main__":
    main()
