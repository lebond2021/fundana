import json, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(sql, p=()):
    return [dict(r) for r in conn.execute(sql, p)]
out = {}
out["estab_future"] = q("SELECT estab_date, COUNT(*) n FROM fund WHERE estab_date >= '2026-12-11' GROUP BY 1 ORDER BY 1")
out["estab_2027_0707"] = q("SELECT COUNT(*) n FROM fund WHERE estab_date='2027-01-07'")[0]["n"]
out["estab_2027_0707_nav"] = q("SELECT COUNT(*) n FROM fund f WHERE f.estab_date='2027-01-07' AND EXISTS (SELECT 1 FROM fund_nav_daily d WHERE d.fcode=f.fcode)")[0]["n"]
out["estab_2027_0707_t"] = q("SELECT COUNT(*) n FROM fund WHERE estab_date='2027-01-07' AND name LIKE '%T'")[0]["n"]
out["estab_null"] = q("SELECT COUNT(*) n FROM fund WHERE estab_date IS NULL OR estab_date=''")[0]["n"]
out["estab_null_no_nav"] = q("SELECT COUNT(*) n FROM fund f WHERE (f.estab_date IS NULL OR f.estab_date='') AND NOT EXISTS (SELECT 1 FROM fund_nav_daily d WHERE d.fcode=f.fcode)")[0]["n"]
out["estab_2027_0707_sample"] = q("SELECT fcode, name, estab_date, fund_status FROM fund WHERE estab_date='2027-01-07' ORDER BY fcode LIMIT 6")
out["no_nav_326_estab"] = q("SELECT CASE WHEN estab_date IS NULL OR estab_date='' THEN 'null' ELSE substr(estab_date,1,4) END y, COUNT(*) n FROM fund f WHERE NOT EXISTS (SELECT 1 FROM fund_nav_daily d WHERE d.fcode=f.fcode) GROUP BY 1 ORDER BY n DESC")
print(json.dumps(out, ensure_ascii=False, default=str))
