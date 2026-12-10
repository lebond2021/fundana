import sqlite3, json, sys
sys.path.insert(0, "/app")
from fundana import universe
from fundana.config import load_config
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
cfg = load_config()
D = "2026-12-09"
print("universe_scope cols:", [r[1] for r in conn.execute("PRAGMA table_info(universe_scope)")])
rows = conn.execute("SELECT business_date, reason, COUNT(*) FROM universe_scope WHERE business_date=? GROUP BY business_date, reason", (D,)).fetchall()
print("scope by reason:", [(r[0],r[1],r[2]) for r in rows])
print("latest scope date:", conn.execute("SELECT MAX(business_date), COUNT(*) FROM universe_scope").fetchone()[:])
pools = universe.build_pools(conn, cfg, D)
print("build_pools monitor/should/screen:", pools["monitor_size"], pools["should_disclose_size"], pools["screening_size"])
print("by_reason:", pools["by_reason"])
print("by_pool:", pools["by_pool"])
print("excluded reasons:", [(r['reason'], r['pool']) for r in pools["excluded"]][:20], "n_excl=", len(pools["excluded"]))
scope = [r[0] for r in conn.execute("SELECT fcode FROM universe_scope WHERE business_date=? AND reason='included'", (D,))]
print("scope included:", len(scope))
print("run cols:", [r[1] for r in conn.execute("PRAGMA table_info(run)")])
