# -*- coding: utf-8 -*-
"""验收脚本：接口 vs 数据库逐字对账 + 统计口径手算复核。

用法：在项目目录下 `python verify_accept.py`（服务需已启动，端口从 config.py 读）
"""
import json
import sqlite3
import sys
import urllib.parse
import urllib.request

import config

DB = config.DB_PATH
BASE = f"http://{config.SERVER['host']}:{config.SERVER['port']}"
if config.SERVER["host"] in ("0.0.0.0", "::"):
    BASE = f"http://127.0.0.1:{config.SERVER['port']}"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

ok = True


def check(cond, msg):
    global ok
    print(("  [OK] " if cond else "  [FAIL] ") + msg)
    if not cond:
        ok = False


def get(path):
    # 参数里带中文（如 region=全部）必须百分号编码，否则 http.client 用 ascii 编码 URL 会报错
    path = urllib.parse.quote(path, safe="/?&=,|")
    with opener.open(BASE + path, timeout=60) as r:
        return r.status, json.loads(r.read())


print("=" * 78)
print("0) 环境：库 = %s，服务 = %s" % (DB, BASE))
print("=" * 78)
if not DB.exists():
    raise SystemExit("数据库不存在，先运行 后台上传.py 导入卷子，或启动 app.py 生成空库。")

con = sqlite3.connect(DB)

print("=" * 78)
print("1) 抽 5 道题：接口返回的 answer / explanation / 选项 与数据库逐字比对")
print("=" * 78)
rows = con.execute(
    """
    SELECT module, id, year, region, qtype, answer, stem,
           opt_a, opt_b, opt_c, opt_d, explanation
    FROM questions
    WHERE has_img = 0 AND answer IN ('A','B','C','D')
      AND length(opt_a) > 0 AND length(opt_b) > 0 AND length(opt_c) > 0 AND length(opt_d) > 0
      AND length(explanation) > 0
      AND module IN ('判断推理','言语理解与表达','常识判断','资料分析','数量关系')
    ORDER BY module, year DESC, id DESC
    """
).fetchall()

pick, seen = [], set()
for r in rows:
    if r[0] not in seen:
        seen.add(r[0])
        pick.append(r)
pick = pick[:5]

ids = [p[1] for p in pick]
status, data = get("/api/quiz?ids=" + ",".join(str(i) for i in ids) + "&n=%d" % len(ids))
check(status == 200, "/api/quiz?ids=... 返回 200")
check(data["count"] == len(ids), "抽到 %d 题（请求 %d 题）" % (data["count"], len(ids)))
by_id = {int(it["id"]): it for it in data["items"]}

for module, qid, year, region, qtype, answer, stem, a, b, c, d, exp in pick:
    it = by_id.get(qid)
    if not it:
        check(False, "id=%s 不在接口返回里" % qid)
        continue
    same = (
        it["answer"] == answer
        and it["explanation"] == exp
        and it["stem"] == stem
        and (it["opt_a"], it["opt_b"], it["opt_c"], it["opt_d"]) == (a, b, c, d)
        and it["module"] == module
        and it["qtype"] == qtype
        and int(it["year"]) == int(year)
        and it["region"] == region
    )
    print("\n--- 第 %d 题  id=%s | %s · %s · %s %s | 答案 %s"
          % (len([1]) if False else ids.index(qid) + 1, qid, module, qtype, year, region, answer))
    print("    题干：%s" % stem.replace("\n", " ")[:60])
    print("    解析开头：%s" % exp.replace("\n", " ")[:60])
    print("    解析结尾：%s" % exp.replace("\n", " ")[-40:])
    check(same, "接口与 DB 逐字一致（答案/解析/题干/四选项/模块/题型/年份/地区）")

print("\n" + "=" * 78)
print("2) 题型级蒙题：接口数字 vs SQL 手算")
print("=" * 78)
status, d = get("/api/answers?level=qtype")
check(status == 200, "/api/answers?level=qtype 返回 200")
qtypes = d["qtypes"]
check(len(qtypes) == 22, "题型数 %d（应为 22）" % len(qtypes))

sql_total = con.execute(
    "SELECT COUNT(*) FROM questions WHERE answer IN ('A','B','C','D')").fetchone()[0]
check(d["total_n"] == sql_total, "总样本 %d == SQL %d" % (d["total_n"], sql_total))

# 逐题型与 SQL 手算比对（全库、全部地区）
sql_map = {}
for module, qtype_, ans, n in con.execute(
        """
        SELECT module, qtype, answer, COUNT(*)
        FROM questions
        WHERE answer IN ('A','B','C','D')
        GROUP BY module, qtype, answer
        """):
    k = (module, qtype_)
    sql_map.setdefault(k, {"A": 0, "B": 0, "C": 0, "D": 0})[ans] = n

bad = 0
for row in qtypes:
    k = (row["module"], row["qtype"])
    exp_counts = sql_map.get(k, {"A": 0, "B": 0, "C": 0, "D": 0})
    exp_n = sum(exp_counts.values())
    if row["n"] != exp_n:
        bad += 1
        print("  [FAIL] %s-%s n=%s 但 SQL=%s" % (k[0], k[1], row["n"], exp_n))
        continue
    for L in "ABCD":
        # 接口占比保留 1 位小数，SQL 手算同样四舍五入，允许 0.1 的展示误差
        got = row["pct"][L] if isinstance(row.get("pct"), dict) else None
        if got is None:
            bad += 1
            print("  [FAIL] %s-%s 缺少 pct.%s" % (k[0], k[1], L))
            continue
        want = round(exp_counts[L] * 100.0 / exp_n, 1) if exp_n else 0.0
        if abs(float(got) - want) > 0.15:
            bad += 1
            print("  [FAIL] %s-%s %s: 接口 %.1f%% vs SQL %.1f%%" % (k[0], k[1], L, float(got), want))
check(bad == 0, "22 个题型的 n 与 A/B/C/D 占比全部与 SQL 手算一致")

# n 阈值规则
for row in qtypes:
    if row["n"] < 50:
        check(row.get("best") == "—" and not row.get("suggest"),
              "%s（n=%d <50）不给建议" % (row["qtype"], row["n"]))
    elif row["n"] < 200:
        check(bool(row.get("warn")), "%s（n=%d <200）标了样本偏少" % (row["qtype"], row["n"]))

# 排序：n 降序
ns = [r["n"] for r in qtypes]
check(ns == sorted(ns, reverse=True), "题型按样本数降序排列")

print("\n" + "=" * 78)
print("3) 复现题榜：接口 total / total_rows vs SQL 手算（同口径重算一遍）")
print("=" * 78)
status, d = get("/api/recurring?min_regions=2&limit=1")
check(status == 200, "/api/recurring 返回 200")

# 手算：只取 has_img=0、题干无 [图]、同 stem 全库出现 <=5 次，再按 dedup_key 聚合出 >=2 个 region
stem_cnt = {}
for stem, n in con.execute(
        "SELECT stem, COUNT(*) FROM questions WHERE has_img = 0 "
        "AND instr(stem, '[图]') = 0 GROUP BY stem"):
    stem_cnt[stem] = n

groups, rows_per = {}, {}
for dedup, stem, region in con.execute(
        "SELECT dedup_key, stem, region FROM questions "
        "WHERE has_img = 0 AND instr(stem, '[图]') = 0 AND dedup_key IS NOT NULL AND dedup_key <> ''"):
    if stem_cnt.get(stem, 0) > 5:
        continue
    groups.setdefault(dedup, set()).add(region)
    rows_per[dedup] = rows_per.get(dedup, 0) + 1

hit = [k for k, regs in groups.items() if len(regs) >= 2]
n_groups = len(hit)
n_rows = sum(rows_per[k] for k in hit)

check(d["total"] == n_groups, "接口 total=%d == SQL 手算 %d 组" % (d["total"], n_groups))
check(d["total_rows"] == n_rows, "接口 total_rows=%d == SQL 手算 %d 行" % (d["total_rows"], n_rows))

status, one = get("/api/recurring?min_regions=2&limit=1")
first = one["items"][0]
status2, det = get("/api/recurring?dedup_key=" + str(first["dedup_key"]))
check(status2 == 200 and det["items"][0]["n_rows"] == first["n_rows"],
      "详情接口与列表一致（%s，%d 道）" % (first["dedup_key"], first["n_rows"]))

print("\n" + "=" * 78)
print("4) 抽题硬条件复核（单人一套内 dedup_key 不重复 / 无图片题 / 答案单字母）")
print("=" * 78)
status, q = get("/api/quiz?region=全部&module=全部&scope=all&n=40")
qids = [it["id"] for it in q["items"]]
keys = con.execute("SELECT id, dedup_key, answer, opt_a, opt_b, opt_c, opt_d, has_img "
                   "FROM questions WHERE id IN (%s)" % ",".join("?" * len(qids)),
                   qids).fetchall()
dedups = [r[1] for r in keys]
check(len(q["items"]) == 40, "n=40 抽到 %d 题" % len(q["items"]))
check(len(set(dedups)) == len(dedups), "一套内 dedup_key 不重复（%d 个）" % len(set(dedups)))
check(all(r[2] in ("A", "B", "C", "D") for r in keys), "全部答案为 A–D 单字母")
check(all("" not in (r[3], r[4], r[5], r[6]) for r in keys), "四选项均非空")
check(all(r[7] == 0 for r in keys), "全部 has_img=0（无图片题）")

status, r3 = get("/api/quiz?scope=recurring&n=10")
check(status == 200 and len(r3["items"]) <= 10, "scope=recurring 抽到 %d 题" % len(r3["items"]))

print("\n" + "=" * 78)
print("结论：" + ("全部通过" if ok else "有失败项，见上方 [FAIL]"))
print("=" * 78)
sys.exit(0 if ok else 1)
