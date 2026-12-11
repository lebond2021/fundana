import json, sqlite3
db = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
db.row_factory = sqlite3.Row
q = """
SELECT fcode, COUNT(*) n, COUNT(DISTINCT unit_nav) d, MIN(unit_nav) mn, MAX(unit_nav) mx,
       MIN(nav_date) a, MAX(nav_date) b
FROM fund_nav_daily GROUP BY fcode HAVING d=1 AND n>=30 ORDER BY n DESC
"""
rows = [dict(r) for r in db.execute(q)]
const = [r for r in rows if r["mn"] == 1.0]
other = [r for r in rows if r["mn"] != 1.0]
out = {"constant_series_n30": len(rows), "constant_at_1": len(const), "constant_other": len(other),
       "other_sample": other[:10], "const_buckets": {}}
for r in const:
    b = ">=1000" if r["n"] >= 1000 else (">=300" if r["n"] >= 300 else (">=100" if r["n"] >= 100 else "30-99"))
    out["const_buckets"][b] = out["const_buckets"].get(b, 0) + 1
# 这些常量序列是否进入正式池/榜单
pub = db.execute("SELECT publication_id, generation FROM publication ORDER BY generation DESC LIMIT 1").fetchone()
out["publication"] = dict(pub) if pub else None
try:
    formal = db.execute("SELECT COUNT(*) c FROM screening_snapshot").fetchone()["c"]
    out["screening_snapshot_rows"] = formal
except Exception as e:
    out["screening_snapshot_rows"] = str(e)
try:
    picks = db.execute("SELECT board, COUNT(*) c FROM screening_pick GROUP BY board ORDER BY c DESC").fetchall()
    out["picks_by_board"] = [dict(r) for r in picks]
except Exception as e:
    out["picks_by_board"] = str(e)
print(json.dumps(out, ensure_ascii=False, indent=1)[:3500])
