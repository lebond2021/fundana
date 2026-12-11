import json, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(sql, p=()):
    return [dict(r) for r in conn.execute(sql, p)]
out = {}
out["by_lifecycle"] = q("SELECT lifecycle_state, COUNT(*) n FROM fund_lifecycle_state GROUP BY 1 ORDER BY n DESC")
out["cross"] = q("SELECT lifecycle_state, disclosure_state, availability_state, COUNT(*) n FROM fund_lifecycle_state GROUP BY 1,2,3 ORDER BY n DESC")
out["estab_2027"] = q("SELECT estab_date, COUNT(*) n FROM fund_lifecycle_state WHERE estab_date >= '2027-01-01' GROUP BY 1 ORDER BY n DESC")
out["estab_2027_cross"] = q("SELECT lifecycle_state, disclosure_state, availability_state, COUNT(*) n FROM fund_lifecycle_state WHERE estab_date = '2027-01-07' GROUP BY 1,2,3")
out["unknown_avail"] = q("SELECT availability_state, COUNT(*) n FROM fund_lifecycle_state WHERE lifecycle_state='UNKNOWN' GROUP BY 1 ORDER BY n DESC")
out["unknown_first_nav"] = q("SELECT CASE WHEN first_nav_date IS NULL THEN 'no_nav' ELSE substr(first_nav_date,1,7) END m, COUNT(*) n FROM fund_lifecycle_state WHERE lifecycle_state='UNKNOWN' GROUP BY 1 ORDER BY n DESC")
out["due_pool"] = q("SELECT COUNT(*) n FROM fund_lifecycle_state WHERE disclosure_state='DUE'")[0]["n"]
out["checked_at"] = q("SELECT checked_at, COUNT(*) n FROM fund_lifecycle_state GROUP BY 1 ORDER BY 1 DESC LIMIT 3")
out["total"] = q("SELECT COUNT(*) n FROM fund_lifecycle_state")[0]["n"]
print(json.dumps(out, ensure_ascii=False, default=str))
