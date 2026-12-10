
"""第三阶段 run_context 快照不可变性专项探针（隔离库，只读生产）。

在临时 SQLite 上跑真实迁移，然后按 7 个场景驱动 runcontext 的真实函数，
逐步打印 run_context / universe_scope 的可见状态。
"""
import json, sqlite3, sys, tempfile, os
from pathlib import Path
sys.path.insert(0, '/app')
from fundana import db, runcontext

class StubCfg:
    def __init__(self, root):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"; self.report_root = root / "reports"
        self.freeze_dir = root / "freeze"; self.code_version = "0.1.0"
        self._universe = {}
    def get(self, *keys, default=None):
        if keys[:1] == ("universe",):
            return self._universe
        return default

tmp = Path(tempfile.mkdtemp())
cfg = StubCfg(tmp)
conn = db.connect(cfg)
db.migrate(conn)

def seed(code, first_seen="2020-01-01", estab="2015-01-01", status="active"):
    conn.execute("INSERT OR REPLACE INTO fund(fcode,name,type_text,type_group,estab_date,"
                 "company_name,fund_status,identity_status,first_seen_date,last_seen_date,updated_at)"
                 " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                 (code, "F"+code, "债券型-测试", "bond", estab, "C", status, "ok",
                  first_seen, "2026-12-07", "2026-12-08T00:00:00+08:00"))
def nav(code, d, v=1.0):
    conn.execute("INSERT OR REPLACE INTO fund_nav_daily(fcode,nav_date,unit_nav,nav_source,revision_no)"
                 " VALUES(?,?,?,?,0)", (code, d, v, "test"))

for i in range(10):
    seed("F%02d" % i); nav("F%02d" % i, "2026-12-07"); nav("F%02d" % i, "2026-12-04")
conn.commit()

def snap(tag):
    rows = [dict(r) for r in conn.execute(
        "SELECT business_date, run_id, screen_run_id, nav_as_of, metric_as_of, universe_size,"
        " covered_on_as_of, coverage_pct, substr(universe_hash,1,10) h, created_at"
        " FROM run_context ORDER BY business_date")]
    scope = conn.execute("SELECT COUNT(*), MIN(created_at), MAX(created_at) FROM universe_scope").fetchone()
    print("  [%s] run_context rows=%d scope_rows=%d scope_created=%s..%s" % (tag, len(rows), scope[0], scope[1], scope[2]))
    for r in rows: print("     ", json.dumps(r, ensure_ascii=False))

print("== S1 同一数据日：早间 daily 成功发布，晚间 daily 再跑 ==")
a = runcontext.build(conn, cfg, "daily-A", "2026-12-07")
runcontext.link_screen_run(conn, "2026-12-07", "screen-A")
runcontext.record_metric_as_of(conn, "2026-12-07", "2026-12-07")
snap("A 发布后")
print("  load_by_run('screen-A') ->", (runcontext.load_by_run(conn, "screen-A") or {}).get("run_id"))
b = runcontext.build(conn, cfg, "daily-B", "2026-12-07")
snap("B 建上下文后（尚未 link）")
print("  load_by_run('screen-A') ->", runcontext.load_by_run(conn, "screen-A"))
print("  load_by_run('daily-A')  ->", runcontext.load_by_run(conn, "daily-A"))

print("\n== S2 同一天多次 --force（第 3 次）==")
runcontext.link_screen_run(conn, "2026-12-07", "screen-B")
c = runcontext.build(conn, cfg, "daily-C", "2026-12-07")
snap("C 建上下文后")
print("  universe_hash 变化:", a["universe_hash"][:10], "->", c["universe_hash"][:10],
      "same" if a["universe_hash"] == c["universe_hash"] else "DIFFERENT")

print("\n== S3 成功发布后，第二轮失败（未走到 link/publish）==")
runcontext.link_screen_run(conn, "2026-12-07", "screen-C")
runcontext.record_metric_as_of(conn, "2026-12-07", "2026-12-07")
ok_row = runcontext.load_by_run(conn, "screen-C")
d = runcontext.build(conn, cfg, "daily-D", "2026-12-07")   # 失败轮也会建上下文
snap("失败轮建上下文后")
print("  已发布轮 screen-C 的上下文 ->", runcontext.load_by_run(conn, "screen-C"))
print("  latest() ->", json.dumps({k: (runcontext.latest(conn) or {}).get(k) for k in
      ("business_date","run_id","screen_run_id","nav_as_of","coverage_pct")}, ensure_ascii=False))

print("\n== S4 同一数据日基金池变化（新增 5 只当日发现的基金）==")
for i in range(5):
    seed("N%02d" % i, first_seen="2026-12-08", estab="2026-11-01"); nav("N%02d" % i, "2026-12-07")
conn.commit()
e = runcontext.build(conn, cfg, "daily-E", "2026-12-07")
snap("E 建上下文后")
print("  universe:", a["universe"], "->", e["universe"], "by_reason:", e["by_reason"])

print("\n== S5 历史日期补跑（12-04）==")
f = runcontext.build(conn, cfg, "daily-F", "2026-12-04")
snap("F 建 12-04 上下文后")
print("  12-07 的上下文还在吗:", runcontext.load(conn, "2026-12-07") is not None)

print("\n== S6 并发/相邻：A 建、B 建、A link、B record ==")
conn.execute("DELETE FROM run_context"); conn.commit()
runcontext.build(conn, cfg, "daily-X", "2026-12-07")
runcontext.build(conn, cfg, "daily-Y", "2026-12-07")
runcontext.link_screen_run(conn, "2026-12-07", "screen-X")
runcontext.record_metric_as_of(conn, "2026-12-07", "2026-12-07")
row = runcontext.load(conn, "2026-12-07")
print("  最终行:", json.dumps({k: row[k] for k in ("run_id","screen_run_id","nav_as_of","metric_as_of")}, ensure_ascii=False))

print("\n== S7 新一轮未完成时，健康页读到的上下文 ==")
conn.execute("DELETE FROM run_context"); conn.commit()
runcontext.build(conn, cfg, "daily-R", "2026-12-07")     # 刚建，随后 metrics 阶段崩
print("  latest()（无 status 字段）->", json.dumps({k: (runcontext.latest(conn) or {}).get(k) for k in
      ("business_date","run_id","screen_run_id","nav_as_of","coverage_pct")}, ensure_ascii=False))
print("  run_context 有 status 列吗:", any(c[1] == "status" for c in conn.execute("PRAGMA table_info(run_context)")))

print("\n== S8 覆盖率始终不足时的回退（ctx.nav_as_of or nav_date）==")
conn.execute("DELETE FROM run_context"); conn.commit()
for i in range(10):
    conn.execute("DELETE FROM fund_nav_daily WHERE fcode=?", ("F%02d" % i,))
conn.commit()
g = runcontext.build(conn, cfg, "daily-G", "2026-12-07")
print("  ctx.nav_as_of =", g["nav_as_of"], "| coverage_pct =", g["coverage_pct"],
      "| by_date 空 =", not g["by_date"])
print("  daily.py 的 as_of = ctx.nav_as_of or nav_date ->", g["nav_as_of"] or "2026-12-07",
      "(回退到任务日，等于把没有覆盖率的日期当成有效日)")
