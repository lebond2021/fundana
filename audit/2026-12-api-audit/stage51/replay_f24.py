"""F-24 真实数据回放（rc6）：用生产 12-08 快照 + 原始响应日期重算日期分类。

对照两遍：
  A) 新代码（原始响应日期优先）        -> 真实异常率
  B) 屏蔽 _raw_snapshot_dates（旧行为）-> 证明 37.94% 是自写旧日期造成的假象
跑在隔离卷 drill2（已迁移 0050），生产库只读挂载，不写生产。
"""
import json, sqlite3, sys

prod_path, drill_path = sys.argv[1], sys.argv[2]
sys.path.insert(0, "/app")
conn = sqlite3.connect(drill_path)
conn.row_factory = sqlite3.Row
conn.execute("PRAGMA foreign_keys=ON")
conn.execute("ATTACH DATABASE ? AS prod", ("file:%s?mode=ro" % prod_path,))
BD = "2026-12-08"
out = {}


def cols(db, table):
    return [r[1] for r in conn.execute("PRAGMA %s.table_info(%s)" % (db, table))]


def copy_table(db_from, table, where, params=()):
    order = cols("main", table)
    src = set(cols(db_from, table))
    shared = [c for c in order if c in src]
    cl = ",".join(shared)
    conn.execute("INSERT OR REPLACE INTO %s(%s) SELECT %s FROM %s.%s WHERE %s"
                 % (table, cl, cl, db_from, table, where), params)
    return len(shared)

out["before"] = {
    "schema": conn.execute("SELECT version FROM schema_migration ORDER BY version DESC LIMIT 1").fetchone()[0],
    "pub_max": conn.execute("SELECT MAX(generation) FROM publication").fetchone()[0],
    "nav_max": conn.execute("SELECT MAX(nav_date) FROM fund_nav_daily").fetchone()[0],
}

conn.execute("DELETE FROM src_snapshot_status WHERE business_date=?", (BD,))
copy_table("prod", "src_snapshot_status", "business_date=?", (BD,))
copy_table("prod", "fund_nav_daily", "nav_date >= '2026-10-01'")
# raw 原始响应是日期证据，必须一起搬（raw_object.bytes_gz 存在库里）
copy_table("prod", "raw_object",
           "sha256 IN (SELECT DISTINCT raw_sha256 FROM prod.src_snapshot_status"
           " WHERE business_date=?)", (BD,))
conn.commit()
out["copied"] = {
    "snapshot_rows": conn.execute("SELECT COUNT(*) FROM src_snapshot_status WHERE business_date=?", (BD,)).fetchone()[0],
    "raw_objects": conn.execute("SELECT COUNT(*) FROM raw_object").fetchone()[0],
    "nav_1207": conn.execute("SELECT COUNT(*) FROM fund_nav_daily WHERE nav_date='2026-12-07'").fetchone()[0],
}

from fundana.config import load_config
from fundana.validate import cross

cfg = load_config("/app")

res_a = cross.check_daily(conn, BD, cfg, run_id="f24-new", nav_as_of="2026-12-07")
sum_a = cross.summarize(conn, batch_id=res_a["batch_id"])
out["A_new_code"] = {k: res_a.get(k) for k in
                     ("batch_id", "written", "pass", "soft", "mismatch", "date_shift_confirmed",
                      "date_shift_suspected", "undetermined", "stale_snapshot_date",
                      "ambiguous_equal_dates", "date_source")}
out["A_summary"] = {k: sum_a.get(k) for k in
                    ("nav_rows", "comparable", "soft", "mismatch", "date_issue", "date_ratio",
                     "soft_ratio", "by_date_class", "by_date_class_all", "stale_snapshot_date",
                     "ambiguous_equal_dates")}

# B) 旧行为：忽略原始响应日期，只用库里 nav_date_md
orig = cross._raw_snapshot_dates
cross._raw_snapshot_dates = lambda conn_, rows: ({}, 0)
try:
    res_b = cross.check_daily(conn, BD, cfg, run_id="f24-old", nav_as_of="2026-12-07")
    sum_b = cross.summarize(conn, batch_id=res_b["batch_id"])
finally:
    cross._raw_snapshot_dates = orig
out["B_old_behaviour"] = {k: res_b.get(k) for k in
                          ("batch_id", "written", "pass", "soft", "mismatch", "date_shift_confirmed",
                           "date_shift_suspected", "undetermined", "stale_snapshot_date",
                           "ambiguous_equal_dates")}
out["B_summary"] = {k: sum_b.get(k) for k in
                    ("nav_rows", "comparable", "soft", "mismatch", "date_issue", "date_ratio",
                     "soft_ratio", "by_date_class", "by_date_class_all")}

# C) 逐只对照：库内日期 vs 原始响应日期
raw_dates, stale = cross._raw_snapshot_dates(
    conn, [dict(r) for r in conn.execute(
        "SELECT code, nav_date_md, raw_sha256 FROM src_snapshot_status WHERE business_date=?", (BD,))])
stored = {r["code"]: (r["nav_date_md"] or "").strip() for r in conn.execute(
    "SELECT code, nav_date_md FROM src_snapshot_status WHERE business_date=?", (BD,))}
diff = {c: {"stored": stored[c], "raw": raw_dates[c]} for c in raw_dates
        if stored.get(c, "") != raw_dates[c]}
out["C_date_evidence"] = {
    "codes_with_raw": len(raw_dates), "stale_rows": stale, "differing_codes": len(diff),
}
from collections import Counter
out["C_date_evidence"]["stored_hist"] = dict(Counter(stored.values()).most_common(6))
out["C_date_evidence"]["raw_hist"] = dict(Counter(raw_dates.values()).most_common(6))
out["C_date_evidence"]["samples"] = list(diff.items())[:5]
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
