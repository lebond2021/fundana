
"""§4 缺口队列功能性专项探针（隔离库，只读生产）。

验证 nav_gap_queue 的发现→入队→消费→重试→放弃 全链路是否真实有效，
并复现"单只基金缺某日"这类缺口为何不会入队。
注意：missing_nav_dates 的分母来自 src_directory（当日名录），必须一并种入。
"""
import sys, tempfile, json
from pathlib import Path
sys.path.insert(0, '/app')
from fundana import db, collect, ops_health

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

tmp = Path(tempfile.mkdtemp()); cfg = StubCfg(tmp)
conn = db.connect(cfg); db.migrate(conn)

def seed(code, status="active", typ="债券型-混合二级"):
    conn.execute("INSERT OR REPLACE INTO fund(fcode,name,type_text,type_group,estab_date,"
                 "company_name,fund_status,identity_status,first_seen_date,last_seen_date,updated_at)"
                 " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                 (code, "F"+code, typ, "bond", "2015-01-01", "C", status, "ok",
                  "2020-01-01", "2026-12-07", "2026-12-08T00:00:00+08:00"))
    conn.execute("INSERT OR REPLACE INTO src_directory(business_date,observed_at,code,name,type_text,raw_sha256)"
                 " VALUES(?,?,?,?,?,?)",
                 ("2026-12-07", "2026-12-07T20:00:00+08:00", code, "F"+code, typ, "x"))
def nav(code, d, v=1.0):
    conn.execute("INSERT OR REPLACE INTO fund_nav_daily(fcode,nav_date,unit_nav,nav_source,revision_no)"
                 " VALUES(?,?,?,?,0)", (code, d, v, "test"))

codes = ["G%02d" % i for i in range(10)]
for c in codes: seed(c); nav(c, "2026-12-03"); nav(c, "2026-12-07")
conn.commit()

print("== 1) 发现：missing_nav_dates('2026-12-03','2026-12-07') ==")
gaps = collect.missing_nav_dates(conn, "2026-12-03", "2026-12-07", types="bond", min_ratio=0.5)
print("  ", json.dumps(gaps, ensure_ascii=False))

print("== 2) 入队：sync_gaps ==")
added = ops_health.sync_gaps(conn, gaps, types="bond", limit=500)
print("   added =", added, " queue rows =", conn.execute("SELECT COUNT(*) FROM nav_gap_queue").fetchone()[0])
print("   stats =", ops_health.gap_stats(conn))

print("== 3) 消费：consume_gaps（5 解决 / 3 抓取失败 / 2 抓到但该日仍无）==")
def fetch_one(fcode):
    i = codes.index(fcode)
    if i < 5:
        nav(fcode, "2026-12-04"); conn.commit(); return {"ok": True}
    if i < 8:
        return {"ok": False, "status": "http_error"}
    return {"ok": True}
st = ops_health.consume_gaps(conn, fetch_one, limit=200, max_attempts=5)
print("  ", st)
for r in conn.execute("SELECT fcode,gap_date,attempts,last_status,resolved_at FROM nav_gap_queue ORDER BY fcode"):
    print("   ", dict(r))

print("== 4) 重试到放弃：再跑 5 轮（全部 fetch_failed）==")
for k in range(5):
    st = ops_health.consume_gaps(conn, lambda c: {"ok": False}, limit=200, max_attempts=5)
    print("   round", k+2, st)
print("   gave_up rows =", conn.execute(
    "SELECT COUNT(*) FROM nav_gap_queue WHERE resolved_at IS NULL AND attempts>=5").fetchone()[0],
    " still open =", conn.execute("SELECT COUNT(*) FROM nav_gap_queue WHERE resolved_at IS NULL").fetchone()[0])

print("== 5) 盲区复现：只有 1 只基金缺某日（其余 9 只有净值）==")
conn.execute("DELETE FROM fund_nav_daily WHERE fcode='G00' AND nav_date='2026-12-07'"); conn.commit()
g2 = collect.missing_nav_dates(conn, "2026-12-04", "2026-12-08", types="bond", min_ratio=0.5)
print("   missing_nav_dates =", json.dumps(g2, ensure_ascii=False), "（若 ratio=0.9 ≥ 0.5 → 不入队）")
print("   missing_codes_on('2026-12-07') =", ops_health.missing_codes_on(conn, "2026-12-07", types="bond"))

print("== 6) 周末/无交易日：start=2026-12-04 end=2026-12-07 ==")
print("   missing_nav_dates =", json.dumps(collect.missing_nav_dates(conn, "2026-12-04", "2026-12-07", types="bond"), ensure_ascii=False))
print("== 7) 全新基金（无任何净值）会不会被 missing_codes_on 抓到 ==")
seed("H99"); conn.commit()
print("   missing_codes_on('2026-12-04') 含 H99 =", "H99" in ops_health.missing_codes_on(conn, "2026-12-04", types="bond", limit=500))
print("== 8) 已清盘基金缺日会不会入队 ==")
seed("L01", status="liquidated"); nav("L01", "2026-12-03"); nav("L01", "2026-12-07"); conn.commit()
print("   missing_codes_on('2026-12-04') 含 L01 =", "L01" in ops_health.missing_codes_on(conn, "2026-12-04", types="bond", limit=500))
