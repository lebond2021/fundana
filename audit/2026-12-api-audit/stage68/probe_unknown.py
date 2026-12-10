import sqlite3, json, sys
from collections import Counter
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
sys.path.insert(0, "/app")
from fundana import universe
try:
    from fundana.config import load_config
    cfg = load_config()
except Exception as exc:
    print("fallback", exc)
    class _Cfg:
        app = {"universe": {"grace_days": 90, "max_stale_days": 365}}
        def get(self, *keys, default=None):
            cur = self.app
            for k in keys:
                if not isinstance(cur, dict) or k not in cur:
                    return default
                cur = cur[k]
            return cur
    cfg = _Cfg()
p = universe.build_pools(conn, cfg, "2026-12-09")
unk = p["unknown"]
print("unknown_n", len(unk), "included", p["should_disclose_size"],
      "grace_days", p["grace_days"], "stale", p["max_stale_days"])
rows = [dict(r) for r in conn.execute(
    "SELECT fcode, estab_date, fund_status, first_seen_date FROM fund WHERE fcode IN (%s)"
    % ",".join("?"*len(unk)), unk)]
print("unk_first_seen", json.dumps(sorted(Counter(r["first_seen_date"] or "NULL" for r in rows).items()), ensure_ascii=False))
print("unk_estab_null", sum(1 for r in rows if not r["estab_date"]),
      "status", json.dumps(Counter(r["fund_status"] for r in rows), ensure_ascii=False))
print("active_never_nav_by_seen", json.dumps([list(x) for x in conn.execute(
    "SELECT f.first_seen_date, COUNT(*) FROM fund f WHERE f.fund_status='active' AND NOT EXISTS("
    "SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode) GROUP BY f.first_seen_date ORDER BY 1")], ensure_ascii=False))
print("pool_never_nav", json.dumps([list(x) for x in conn.execute(
    "SELECT f.first_seen_date, COUNT(*) FROM fund f WHERE f.fund_status='active' AND NOT EXISTS("
    "SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode) AND f.fcode IN (%s) GROUP BY 1" % ",".join("?"*len(unk)), unk)], ensure_ascii=False))
