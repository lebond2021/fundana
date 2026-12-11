import json, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(sql, p=()):
    return [dict(r) for r in conn.execute(sql, p)]
out = {}
out["fund_tables"] = [r["name"] for r in q("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE '%fund%' AND name NOT LIKE 'fund\\_%' ESCAPE '\\'")]
out["cols_fund"] = [r["name"] for r in q("PRAGMA table_info(fund)")] if any(r["name"]=="fund" for r in q("SELECT name FROM sqlite_master WHERE type='table'")) else None
out["fund_sample"] = q("SELECT * FROM fund LIMIT 2") if out["cols_fund"] else None
out["n_fund"] = q("SELECT COUNT(*) n FROM fund")[0]["n"] if out["cols_fund"] else None
out["t_suffix"] = q("SELECT COUNT(*) n FROM fund WHERE name LIKE '%T'")[0]["n"] if out["cols_fund"] else None
out["t_suffix_no_nav"] = q("SELECT COUNT(*) n FROM fund f WHERE f.name LIKE '%T' AND NOT EXISTS (SELECT 1 FROM fund_nav_daily d WHERE d.fcode=f.fcode)")[0]["n"] if out["cols_fund"] else None
out["not_checked_t"] = q("SELECT COUNT(*) n FROM fund_lifecycle_state s JOIN fund f ON f.fcode=s.fcode WHERE s.availability_state='NOT_CHECKED' AND f.name LIKE '%T'")[0]["n"] if out["cols_fund"] else None
out["not_checked_total"] = q("SELECT COUNT(*) n FROM fund_lifecycle_state WHERE availability_state='NOT_CHECKED'")[0]["n"]
out["no_nav_total"] = q("SELECT COUNT(*) n FROM fund f WHERE NOT EXISTS (SELECT 1 FROM fund_nav_daily d WHERE d.fcode=f.fcode)")[0]["n"] if out["cols_fund"] else None
print(json.dumps(out, ensure_ascii=False, default=str))
