import json, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(sql, p=()):
    return [dict(r) for r in conn.execute(sql, p)]
out = {}
out["jbgk_rows"] = q("SELECT COUNT(*) n FROM src_jbgk_profile")[0]["n"]
out["jbgk_latest"] = q("SELECT MAX(business_date) d FROM src_jbgk_profile")[0]["d"]
out["jbgk_for_314"] = q(
    "SELECT COUNT(*) n, SUM(CASE WHEN p.estab_date IS NOT NULL AND p.estab_date<>'' THEN 1 ELSE 0 END) with_estab "
    "FROM (SELECT fcode FROM fund_lifecycle_state WHERE availability_state='NOT_CHECKED') s "
    "JOIN src_jbgk_profile p ON p.code=s.fcode")
out["jbgk_for_314_latest"] = q(
    "SELECT COUNT(*) n, SUM(CASE WHEN p.estab_date IS NOT NULL AND p.estab_date<>'' THEN 1 ELSE 0 END) with_estab "
    "FROM (SELECT fcode FROM fund_lifecycle_state WHERE availability_state='NOT_CHECKED') s "
    "JOIN src_jbgk_profile p ON p.code=s.fcode AND p.business_date=(SELECT MAX(business_date) FROM src_jbgk_profile)")
out["fund_estab_null_total"] = q("SELECT COUNT(*) n FROM fund WHERE estab_date IS NULL OR estab_date=''")[0]["n"]
out["fund_estab_null_with_jbgk"] = q(
    "SELECT COUNT(*) n FROM fund f WHERE (f.estab_date IS NULL OR f.estab_date='') AND EXISTS "
    "(SELECT 1 FROM src_jbgk_profile p WHERE p.code=f.fcode AND p.estab_date IS NOT NULL AND p.estab_date<>'')")[0]["n"]
out["cols_jbgk"] = [r["name"] for r in q("PRAGMA table_info(src_jbgk_profile)")]
print(json.dumps(out, ensure_ascii=False, default=str))
