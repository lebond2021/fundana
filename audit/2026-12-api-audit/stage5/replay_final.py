"""Gen94 事故回放（终版，跑在 rc2 镜像上）：0043 快照 -> 迁移 0050 -> 用生产 12-08 快照重算校验。

输入：prod 库只读挂载 + drill2 卷（第四阶段 13:19 的 var 快照）。
输出：迁移清单、soft 改判矩阵、新口径汇总、guard 结论。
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

# 1) 迁移前事实
out["before"] = {
    "schema_version": conn.execute(
        "SELECT version FROM schema_migration ORDER BY version DESC LIMIT 1").fetchone()[0],
    "publication_max_generation": conn.execute("SELECT MAX(generation) FROM publication").fetchone()[0],
    "cross_1208_rows": conn.execute(
        "SELECT COUNT(*) FROM nav_cross_check WHERE business_date=?", (BD,)).fetchone()[0],
    "has_run_context_v2": bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='run_context_v2'").fetchone()),
}

# 2) 迁移
from fundana.config import load_config
from fundana import db as db_mod
cfg = load_config("/app")
try:
    applied = db_mod.migrate(conn, cfg)
except TypeError:
    applied = db_mod.migrate(conn)
conn.commit()
out["migrations_applied"] = applied if isinstance(applied, list) else str(applied)
out["after_schema"] = conn.execute(
    "SELECT version FROM schema_migration ORDER BY version DESC LIMIT 1").fetchone()[0]

# 3) 搬生产 12-08 快照 + 近期净值（回放必须用真实上游值，否则 alt_hits 无对象可比）
conn.execute("DELETE FROM src_snapshot_status WHERE business_date=?", (BD,))
n_snap = copy_table("prod", "src_snapshot_status", "business_date=?", (BD,))
conn.commit()
nav_shared = copy_table("prod", "fund_nav_daily", "nav_date >= '2026-10-01'")
conn.commit()
out["copied"] = {"snapshot_cols": n_snap,
                 "snapshot_rows": conn.execute(
                     "SELECT COUNT(*) FROM src_snapshot_status WHERE business_date=?", (BD,)).fetchone()[0],
                 "nav_cols": nav_shared,
                 "nav_max": conn.execute("SELECT MAX(nav_date) FROM fund_nav_daily").fetchone()[0],
                 "nav_rows_1207": conn.execute(
                     "SELECT COUNT(*) FROM fund_nav_daily WHERE nav_date='2026-12-07'").fetchone()[0]}

# 4) 用新代码重算 12-08 校验
from fundana.validate import cross
res = cross.check_daily(conn, BD, cfg, run_id="gen94-replay", nav_as_of="2026-12-07")
conn.commit()
out["replay"] = {k: res.get(k) for k in
                 ("batch_id", "written", "funds", "pass", "mismatch", "soft",
                  "date_shift_confirmed", "date_shift_suspected", "stale", "undetermined")}

# 5) 与生产原判逐只对比（prod 侧取原始 status）
rows = conn.execute("""
 SELECT p.status AS old_s, n.status AS new_s, n.date_class AS new_c, COUNT(*) n
   FROM prod.nav_cross_check p
   JOIN nav_cross_check n
     ON n.business_date=p.business_date AND n.fcode=p.fcode AND n.field=p.field
    AND n.source_a=p.source_a AND n.source_b=p.source_b AND n.batch_id=?
  WHERE p.business_date=? AND p.field='unit_nav'
  GROUP BY 1,2,3 ORDER BY 4 DESC""", (res["batch_id"], BD)).fetchall()
out["transition"] = {"%s -> %s/%s" % (r["old_s"], r["new_s"], r["new_c"]): r["n"] for r in rows}
out["prod_original"] = {r["status"]: r["n"] for r in conn.execute(
    "SELECT status, COUNT(*) n FROM prod.nav_cross_check WHERE business_date=? AND field='unit_nav' GROUP BY 1", (BD,))}

# 6) 新口径汇总 + 旧口径（按业务日 12-07）对照
summ = cross.summarize(conn, batch_id=res["batch_id"])
out["summary"] = {k: summ.get(k) for k in
                  ("comparable", "mismatch", "soft", "soft_ratio", "mismatch_ratio",
                   "date_issue", "nav_rows", "date_ratio", "by_date_class", "legacy_rows")}
old_way = cross.summarize(conn, business_date="2026-12-07")
out["old_gate_view"] = {"business_date": "2026-12-07", "total": old_way.get("total"),
                        "comparable": old_way.get("comparable"),
                        "date_ratio": old_way.get("date_ratio")}

# 7) guard 在事故行上的结论
from fundana.publish import guard as guard_mod
SCREEN = "20261208T073224-screen-75f289"
out["guard"] = guard_mod.precheck(conn, cfg, SCREEN, as_of="2026-12-07")

print(json.dumps(out, ensure_ascii=False, indent=1))
