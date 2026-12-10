
"""§5 异常空榜门禁集成测试（隔离库，真实 guard.precheck + emptycheck）。

不是单测 emptycheck.classify，而是按 §5 列的六类绕过场景驱动真实 precheck，
看它到底拦不拦。cfg 用最小 StubCfg（precheck 只用 quality.nav_age_limit_days）。
"""
import sys, tempfile, json
from pathlib import Path
sys.path.insert(0, '/app')
from fundana import db
from fundana.publish import guard, emptycheck

class StubCfg:
    def __init__(self, root):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"; self.report_root = root / "reports"
        self.freeze_dir = root / "freeze"; self.code_version = "0.1.0"
        self._quality = {"nav_age_limit_days": 10}
        self._universe = {}
    def get(self, *keys, default=None):
        if keys[:1] == ("quality",):
            return self._quality
        if keys[:1] == ("universe",):
            return self._universe
        return default

tmp = Path(tempfile.mkdtemp()); cfg = StubCfg(tmp)
conn = db.connect(cfg); db.migrate(conn)

def run(rid, *, status="done", universe=8000, base=3000, formal=160, locked=12,
        nav="2026-12-07", metric="2026-12-07", biz="2026-12-08", fresh=None):
    conn.execute("INSERT OR REPLACE INTO screen_run(run_id,profile,config_hash,code_version,"
                 "formula_contract,universe_count,base_pass_count,formal_count,locked_count,"
                 "status,created_at,business_date,nav_as_of,metric_as_of,freshness_json)"
                 " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                 (rid, "p", "h", "0.1.0", "fc", universe, base, formal, locked, status,
                  "2026-12-08T13:00:00+08:00", biz, nav, metric, json.dumps(fresh or {})))
def pick(rid, board, n, start=0):
    for i in range(n):
        conn.execute("INSERT OR REPLACE INTO screen_pick(run_id,board,rank,fcode,formal_score)"
                     " VALUES(?,?,?,?,?)", (rid, board, i+1, "P%04d" % (start+i), 1.0))
def decisions(rid, code, n):
    for i in range(n):
        conn.execute("INSERT OR REPLACE INTO screen_decision(run_id,fcode,layer_reached,"
                     "passed,reason_codes_json) VALUES(?,?,?,?,?)",
                     (rid, "D%04d" % i, "base", 0, json.dumps([code])))
def pub(pid, rid, gen, nav="2026-12-07"):
    conn.execute("INSERT OR REPLACE INTO publication(publication_id,run_id,generation,created_at,"
                 "revision_path,status,nav_as_of,metric_as_of) VALUES(?,?,?,?,?,?,?,?)",
                 (pid, rid, gen, "2026-12-07T00:00:00+08:00", "/x", "committed", nav, nav))

def show(tag, expect, rid):
    rep = guard.precheck(conn, cfg, rid, as_of="2026-12-07")
    cls = (rep.get("empty") or {}).get("class")
    print("  [%s] ok=%s class=%s problems=%s" % (tag, rep["ok"], cls, rep["problems"]))
    print("       counts=%s" % {k: v for k, v in rep["counts"].items() if v})
    print("       期望=%s" % expect)
    return rep

print("== 基线：上一代已发布（generation 94）==")
pub("PUB94", "OLD94", 94)
run("BASE1", biz="2026-12-04", universe=8245, base=3074, formal=156)   # 历史基线，供 universe_collapsed 判据
run("OLD94", base=3075, formal=160); pick("OLD94", "bond_core10", 10)
conn.commit()

print("== S1 全空榜：status=done、base_pass=0、无拒绝原因 ==")
run("S1", base=0, formal=0, locked=0); conn.commit()
show("S1", "应拦，class=criteria_empty（合法空榜仍拦）", "S1")

print("== S2 全空榜：拒绝原因以 metric_lookahead 为主 ==")
run("S2", base=0, formal=0, locked=0); decisions("S2", "metric_lookahead", 3000); conn.commit()
show("S2", "应拦，class=context_inconsistent", "S2")

print("== S3 全空榜：status=failed ==")
run("S3", status="failed", base=0, formal=0, locked=0); conn.commit()
show("S3", "应拦，class=compute_failed", "S3")

print("== S4 盲区A：base_pass=0、formal=0，但 watch 榜有 100 只 ==")
run("S4", base=0, formal=0, locked=0); pick("S4", "bond_watch", 100); conn.commit()
show("S4", "会不会因为 sum(counts)>0 直接放行？", "S4")

print("== S5 盲区B：base_pass=0、formal=0，但 locked 榜结转 12 只 ==")
run("S5", base=0, formal=0, locked=12); pick("S5", "bond_locked", 12); conn.commit()
show("S5", "会不会放行？", "S5")

print("== S6 盲区C：榜单非空但 status=running ==")
run("S6", status="running", base=3000, formal=160); pick("S6", "bond_stable", 33); conn.commit()
show("S6", "应拦（status 检查）", "S6")

print("== S7 盲区D：全空榜 + nav_as_of 与 as_of 不一致 ==")
run("S7", base=0, formal=0, locked=0, nav="2026-12-04"); conn.commit()
show("S7", "应拦（as_of_mismatch + empty）", "S7")

print("== S8 盲区E：榜单非空但 metric_as_of 早于 nav_as_of（指标过期）==")
run("S8", metric="2026-12-04", nav="2026-12-07"); pick("S8", "bond_stable", 33); conn.commit()
show("S8", "precheck 是否检查 metric_as_of？", "S8")

print("== S9 历史残留：nav_as_of 比 business_date 老 15 天、全空榜 ==")
run("S9", base=0, formal=0, locked=0, nav="2026-11-23", biz="2026-12-08"); conn.commit()
show("S9", "应拦，class=stale_as_of", "S9")

print("== S10 与当前发布榜单完全相同的重复发布 ==")
run("S10", base=3075, formal=160); pick("S10", "bond_core10", 10); conn.commit()
rep = guard.precheck(conn, cfg, "S10", as_of="2026-12-07")
print("  [S10] ok=%s warnings=%s duplicate_of=%s" % (rep["ok"], rep["warnings"], rep["duplicate_of"]))

print("== S11 空榜 + 基金池塌陷（universe 100 vs 历史 8000）==")
run("S11", universe=100, base=0, formal=0, locked=0); conn.commit()
show("S11", "应拦，class=universe_collapsed", "S11")
