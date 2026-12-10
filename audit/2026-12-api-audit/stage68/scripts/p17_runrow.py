
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(s,a=()): return conn.execute(s,a).fetchall()
r = q("SELECT * FROM screen_run WHERE run_id=?", ("20261209T073753-screen-a6bbca",))[0]
print(json.dumps({k: r[k] for k in r.keys() if k not in ("board_trim_json","freshness_json")}, ensure_ascii=False, indent=1))
print("== board_trim_json ==")
print(json.dumps(json.loads(r["board_trim_json"] or "{}"), ensure_ascii=False, indent=1)[:2500])
print("== freshness_json ==")
print(json.dumps(json.loads(r["freshness_json"] or "{}"), ensure_ascii=False, indent=1)[:1200])
print("== research pool ==")
for x in q("SELECT bucket, COUNT(*) n FROM screen_research_pool WHERE run_id=? GROUP BY 1", ("20261209T073753-screen-a6bbca",)):
    print(dict(x))
print("== publication latest ==")
cols=[c[1] for c in q("PRAGMA table_info(publication)")]
print(cols)
for x in q("SELECT * FROM publication ORDER BY rowid DESC LIMIT 2"):
    d=dict(x); print({k:d[k] for k in list(d)[:14]})
