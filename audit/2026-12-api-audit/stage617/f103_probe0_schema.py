"""F-103 探针 0：只读探查库结构与相关表（不写库）。"""
import sqlite3, json, sys

DB = "file:/app/var/db/fundana.db?mode=ro"
con = sqlite3.connect(DB, uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()

def q(sql, *p):
    return [dict(r) for r in cur.execute(sql, p).fetchall()]

print("== sqlite ==", sqlite3.sqlite_version)
tables = [r["name"] for r in q("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
print("== table count ==", len(tables))
print(json.dumps(tables, ensure_ascii=False))

print("\n== fund columns ==")
cols = q("PRAGMA table_info(fund)")
print(json.dumps([c["name"] for c in cols], ensure_ascii=False))
print("fund rows:", cur.execute("SELECT COUNT(*) FROM fund").fetchone()[0])

print("\n== fund sample (5) ==")
print(json.dumps(q("SELECT * FROM fund LIMIT 5"), ensure_ascii=False, default=str)[:2000])

# 关键表是否存在
for t in ("fund_nav_daily","fund_meta","fund_lifecycle","disclosure","raw_announcement",
          "fund_announcement","publication","run_context","coverage_evidence","nav_evidence"):
    print(t, "->", t in tables)

print("\n== schema_version / migrations ==")
try:
    print(json.dumps(q("SELECT * FROM schema_migrations ORDER BY 1 DESC LIMIT 5"), ensure_ascii=False, default=str))
except Exception as e:
    print("schema_migrations:", e)
for t in tables:
    if "meta" in t or "schema" in t or "migrat" in t:
        print("candidate table:", t, q("SELECT COUNT(*) c FROM %s" % t))
