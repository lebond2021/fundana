import json, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(sql, p=()):
    return [dict(r) for r in conn.execute(sql, p)]
out = {}
out["jbgk_rows_total"] = q("SELECT COUNT(*) n FROM src_jbgk_profile")[0]["n"]
out["covers"] = q(
    "SELECT COUNT(*) n, SUM(CASE WHEN p.estab_date IS NOT NULL AND p.estab_date<>'' THEN 1 ELSE 0 END) with_estab "
    "FROM (SELECT fcode FROM fund_lifecycle_state WHERE availability_state='NOT_CHECKED') s "
    "LEFT JOIN src_jbgk_profile p ON p.code=s.fcode AND p.business_date=(SELECT MAX(business_date) FROM src_jbgk_profile)")
out["estab_dist"] = q(
    "SELECT p.estab_date, COUNT(*) n FROM (SELECT fcode FROM fund_lifecycle_state WHERE availability_state='NOT_CHECKED') s "
    "JOIN src_jbgk_profile p ON p.code=s.fcode AND p.business_date=(SELECT MAX(business_date) FROM src_jbgk_profile) "
    "GROUP BY 1 ORDER BY n DESC LIMIT 12")
out["any_2027"] = q(
    "SELECT COUNT(*) n FROM (SELECT fcode FROM fund_lifecycle_state WHERE availability_state='NOT_CHECKED') s "
    "JOIN src_jbgk_profile p ON p.code=s.fcode WHERE p.estab_date LIKE '2027%'")
out["non_bond_314"] = q(
    "SELECT f.type_group, COUNT(*) n FROM fund_lifecycle_state s JOIN fund f ON f.fcode=s.fcode "
    "WHERE s.availability_state='NOT_CHECKED' GROUP BY 1")
print(json.dumps(out, ensure_ascii=False, default=str))
