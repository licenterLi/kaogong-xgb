# -*- coding: utf-8 -*-
"""一次性自检：入库 -> 训练 -> 预测 -> 组卷配额。"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import db
import config
import predict as P

CSV = config.OUTPUT_DIR / "题目表.csv"


def main():
    t0 = time.time()
    con = db.connect()
    db.init_db(con)
    n = con.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
    print(f"[1] 现有题目 {n} 条（库：{config.DB_PATH}）")
    if n == 0:
        if not CSV.exists():
            print(f"    库是空的，也找不到 {CSV}。先用 后台上传.py 导入卷子。")
            return
        r = db.seed_from_csv(con, CSV)
        print(f"    首次入库：新增 {r['new']}，重复 {r['dup']}，耗时 {time.time()-t0:.1f}s")

    ov = db.overview(con)
    print(f"[2] 总量 {ov['total']}，去重后 {ov['unique']}，重复率 {ov['dup_rate']:.2%}，"
          f"卷 {ov['papers']}，地区 {ov['regions']}，年份 {ov['year_min']}-{ov['year_max']}")

    m = P.train(con)
    if "error" in m:
        print("[3] 训练失败：" + m["error"])
        return
    keys = ("train_rows", "test_rows", "blend_mae", "baseline_mae",
            "blend_top3_hit", "baseline_top3_hit", "appear_auc", "appear_auc_rule")
    print("[3] 训练：" + json.dumps({k: m[k] for k in keys if k in m}, ensure_ascii=False))
    print("    重要性：", json.dumps({k: v for k, v in list(m.get("feature_importance", {}).items())[:6]},
                                 ensure_ascii=False))

    res = P.predict_next(con, "国考", 2027)
    if "error" in res:
        print("[4] 预测失败：" + res["error"])
        return
    print(f"[4] 2027 国考预测总题量 {res['total_pred']}；模块：{res['by_module']}")
    for it in res["items"][:10]:
        print(f"    {it['module']:<8}{it['qtype']:<8} 预测 {it['pred_count']:>5}  "
              f"去年 {it['last_year']:>3}  近三年均值 {it['mean3']:>5}  {it['trend']}")

    alloc = P.suggest_allocation(res, total_questions=40)
    print("[5] 组卷配额：", json.dumps(alloc, ensure_ascii=False))
    picked = db.sample_questions(con, alloc, region_pref="国考", year_from=2022)
    print(f"    实抽 {len(picked)} 题；示例：{picked[0]['year']} {picked[0]['qtype']} {picked[0]['stem'][:30]}")
    print(f"耗时 {time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()
