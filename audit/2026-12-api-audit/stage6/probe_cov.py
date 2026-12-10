import sqlite3,json
from fundana import freshness
c=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True)
cov=freshness.nav_coverage(c, types=["bond"], as_of="2026-12-09")
print(json.dumps({k:v for k,v in cov.items() if k!="codes"},ensure_ascii=False)[:900])
