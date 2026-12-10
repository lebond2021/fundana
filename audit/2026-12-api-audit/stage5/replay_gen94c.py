"""回放 C：补齐生产 fund_nav_daily 后重跑 12-08 校验，验证 soft 是否被改判为日期错位。

只读挂载生产库（/prod），写 drill（/app/var）。
"""
import json, sqlite3, sys

prod_path, drill_path = sys.argv[1], sys.argv[2]
drill = sqlite3.connect(drill_path)
drill.row_factory = sqlite3.Row
drill.execute("PRAGMA foreign_keys=ON")
drill.execute("ATTACH DATABASE ? AS prod", ("file:%s?mode=ro" % prod_path,))

def cols(conn, db, table):
    return [r[1] for r in conn.execute("PRAGMA %s.table_info(%s)" % (db, table)) if r[1]]

out = {}

# 1) 生产原始 17,062 行留底
drill.execute("DROP TABLE IF EXISTS temp._orig_cross")
drill.execute("CREATE TEMP TABLE _orig_cross AS SELECT * FROM prod.nav_cross_check "
              "WHERE business_date='2026-12-08' AND field='unit_nav'")
out["orig_rows"] = drill.execute("SELECT COUNT(*) FROM temp._orig_cross").fetchone()[0]

# 2) 补净值：按列交集把生产最近净值搬进 drill（缺的正是 12-05..12-07）
dcols = set(cols(drill, "main", "fund_nav_daily"))
pcols = set(cols(drill, "prod", "fund_nav_daily"))
order = [r[1] for r in drill.execute("PRAGMA main.table_info(fund_nav_daily)")]
shared = [c for c in order if c in dcols and c in pcols]
cl = ",".join(shared)
before = drill.execute("SELECT COALESCE(MAX(nav_date),'') m, COUNT(*) n FROM fund_nav_daily").fetchone()
drill.execute("INSERT OR REPLACE INTO fund_nav_daily(%s) SELECT %s FROM prod.fund_nav_daily "
              "WHERE nav_date >= '2026-10-01'" % (cl, cl))
after = drill.execute("SELECT COALESCE(MAX(nav_date),'') m, COUNT(*) n FROM fund_nav_daily").fetchone()
out["nav_before"] = {"max_date": before["m"], "rows": before["n"]}
out["nav_after"] = {"max_date": after["m"], "rows": after["n"]}
out["nav_by_date"] = {r["nav_date"]: r["n"] for r in drill.execute(
    "SELECT nav_date, COUNT(*) n FROM fund_nav_daily WHERE nav_date>='2026-11-28' GROUP BY 1 ORDER BY 1")}

# 3) 确认 12-08 快照行仍在
out["snapshot_1208"] = drill.execute(
    "SELECT COUNT(*) FROM src_snapshot_status WHERE business_date='2026-12-08'").fetchone()[0]

# 4) 重跑
from fundana.config import load_config
from fundana.validate import cross

cfg = load_config("/app")
# 清掉回放 B 留下的 12-08 行（原始行已存 temp._orig_cross），避免跨批次重复
drill.execute("DELETE FROM nav_cross_check WHERE business_date='2026-12-08'")
res = cross.check_daily(drill, "2026-12-08", cfg, run_id="replay-c",
                        nav_as_of="2026-12-07")
drill.commit()
out["replay"] = {k: res.get(k) for k in
                 ("batch_id", "written", "funds", "pass", "mismatch", "soft",
                  "date_shift_confirmed", "date_shift_suspected", "stale",
                  "undetermined")}

# 5) 新旧分类矩阵
rows = drill.execute("""
 SELECT o.status AS old_s, n.status AS new_s, n.date_class AS new_c, COUNT(*) n
 FROM temp._orig_cross o LEFT JOIN nav_cross_check n
   ON n.business_date=o.business_date AND n.fcode=o.fcode AND n.field=o.field
  AND n.source_a=o.source_a AND n.source_b=o.source_b AND n.batch_id=?
 GROUP BY 1,2,3 ORDER BY 4 DESC""", (res["batch_id"],)).fetchall()
out["transition"] = {"%s -> %s/%s" % (r["old_s"], r["new_s"], r["new_c"]): r["n"] for r in rows}

# 6) 新口径汇总 + 旧口径对照
summ = cross.summarize(drill, batch_id=res["batch_id"])
out["summary"] = {k: summ.get(k) for k in
                  ("comparable", "mismatch", "soft", "mismatch_ratio", "soft_ratio",
                   "date_issue", "nav_rows", "date_ratio", "by_date_class", "legacy_rows")}
old = drill.execute("SELECT status, COUNT(*) n FROM temp._orig_cross GROUP BY 1").fetchall()
out["old_status"] = {r["status"]: r["n"] for r in old}

# 7) 抽样
out["sample"] = [dict(r) for r in drill.execute("""
 SELECT o.fcode, o.value_a, o.value_b, n.status AS new_status, n.date_class
 FROM temp._orig_cross o JOIN nav_cross_check n
   ON n.business_date=o.business_date AND n.fcode=o.fcode AND n.field=o.field
  AND n.source_a=o.source_a AND n.source_b=o.source_b AND n.batch_id=?
 WHERE o.status='soft' AND n.date_class='date_shift_confirmed' LIMIT 5""",
                                   (res["batch_id"],))]
print(json.dumps(out, ensure_ascii=False, indent=1))
