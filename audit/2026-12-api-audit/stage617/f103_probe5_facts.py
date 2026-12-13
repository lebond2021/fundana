"""F-103 探针 5：纯 SQL 事实核对（只读）。"""
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
def one(sql,*p):
    return cur.execute(sql,p).fetchone()[0]
def q(sql,*p): return [dict(r) for r in cur.execute(sql,p).fetchall()]

print("fund total", one("SELECT COUNT(*) FROM fund"))
print("fund estab NULL", one("SELECT COUNT(*) FROM fund WHERE estab_date IS NULL OR estab_date=''"))
print("fund estab > 2026-12-11", one("SELECT COUNT(*) FROM fund WHERE estab_date > '2026-12-11'"))
print("fund estab_verified_at not null", one("SELECT COUNT(*) FROM fund WHERE COALESCE(estab_verified_at,'')<>''"))
print("fund estab_source not null", one("SELECT COUNT(*) FROM fund WHERE COALESCE(estab_source,'')<>''"))
print("fund status dist", q("SELECT fund_status, COUNT(*) n FROM fund GROUP BY 1"))
print("no nav at all (all status)", one("SELECT COUNT(*) FROM fund f WHERE NOT EXISTS(SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode)"))
print("no nav at all & active", one("SELECT COUNT(*) FROM fund f WHERE f.fund_status='active' AND NOT EXISTS(SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode)"))
print("no nav at all & estab NULL", one("SELECT COUNT(*) FROM fund f WHERE (f.estab_date IS NULL OR f.estab_date='') AND NOT EXISTS(SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode)"))
print("no nav at all & estab future", one("SELECT COUNT(*) FROM fund f WHERE f.estab_date > '2026-12-11' AND NOT EXISTS(SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode)"))

print("\n== publication ==")
print(json.dumps(q("SELECT publication_id,generation,status,nav_as_of,metric_as_of,coverage_as_of,coverage_pct,coverage_qualified,coverage_basis,created_at FROM publication ORDER BY created_at DESC LIMIT 4"), ensure_ascii=False, default=str))
print("\n== run_context ==")
print(json.dumps(q("SELECT * FROM run_context"), ensure_ascii=False, default=str))

print("\n== universe_scope_v2 按 context ==")
print(json.dumps(q("SELECT context_id, COUNT(*) n, SUM(included) inc FROM universe_scope_v2 GROUP BY context_id"), ensure_ascii=False))
