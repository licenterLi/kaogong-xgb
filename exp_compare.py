# -*- coding: utf-8 -*-
"""模型方案对比：朴素基线 / XGB 原始 / XGB 对数 / 混合 / 岭回归。"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.linear_model import Ridge

sys.path.insert(0, str(Path(__file__).parent))
import db
import predict as P


def top3_scores(ev, pred_col):
    hits, rhos = [], []
    for (region, module), g in ev.groupby(["region", "module"]):
        if g["count"].sum() < 3:
            continue
        a = set(g.sort_values("count", ascending=False).head(3)["qtype"])
        p = set(g.sort_values(pred_col, ascending=False).head(3)["qtype"])
        hits.append(len(a & p) / 3)
        if g[pred_col].nunique() > 1 and g["count"].nunique() > 1:
            r = spearmanr(g[pred_col], g["count"]).correlation
            if not np.isnan(r):
                rhos.append(r)
    return (round(float(np.mean(hits)), 3) if hits else None,
            round(float(np.mean(rhos)), 3) if rhos else None)


def main():
    con = db.connect()
    panel = P.build_panel(con)
    df = P.add_features(panel)
    usable = df.dropna(subset=["c1", "c2", "c3"])
    tr = usable[usable["year"] <= 2024]
    te = usable[usable["year"].isin([2025, 2026])].copy()
    print(f"train={len(tr)} test={len(te)} 年份={sorted(usable['year'].unique())}")

    Xtr, ytr = tr[P.FEATURES], tr["count"].values
    Xte = te[P.FEATURES]
    te["pred_base"] = te["mean3"].fillna(0).values

    m = P._make_reg()
    m.fit(Xtr, ytr)
    te["pred_xgb"] = np.clip(m.predict(Xte), 0, None)

    ml = P._make_reg()
    ml.fit(Xtr, np.log1p(ytr))
    te["pred_log"] = np.clip(np.expm1(ml.predict(Xte)), 0, None)

    te["pred_blend"] = 0.5 * te["pred_xgb"] + 0.5 * te["pred_base"]
    te["pred_blend2"] = 0.35 * te["pred_xgb"] + 0.65 * te["pred_base"]

    rg = Ridge(alpha=1.0)
    Ztr = Xtr.fillna(0).values
    Zte = Xte.fillna(0).values
    rg.fit(Ztr, ytr)
    te["pred_ridge"] = np.clip(rg.predict(Zte), 0, None)

    rows = []
    for col, name in [("pred_base", "近三年均值(基线)"), ("pred_xgb", "XGBoost 原始"),
                      ("pred_log", "XGBoost 对数"), ("pred_blend", "混合 0.5/0.5"),
                      ("pred_blend2", "混合 0.35/0.65"), ("pred_ridge", "岭回归")]:
        mae = float(np.mean(np.abs(te[col] - te["count"])))
        rmse = float(np.sqrt(np.mean((te[col] - te["count"]) ** 2)))
        t3, rho = top3_scores(te, col)
        rows.append({"方案": name, "MAE": round(mae, 3), "RMSE": round(rmse, 3),
                     "Top3命中": t3, "Spearman": rho})
    print(pd.DataFrame(rows).to_string(index=False))

    # 整数取整后的真实感评估（组卷只用整数）
    te["pred_blend_round"] = te["pred_blend"].round()
    print("\n取整后 MAE:", round(float(np.mean(np.abs(te["pred_blend_round"] - te["count"]))), 3))


if __name__ == "__main__":
    main()
