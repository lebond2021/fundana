"""F-103 探针 2：相关表结构（只读）。"""
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
for t in ("raw_object","raw_evidence_gap","fund_lifecycle","fund_lifecycle_state",
          "src_jbgk_profile","fund_nav_daily","fund_coverage","nav_gap_queue",
          "publication","run_context","universe_scope_v2","publication_attempt"):
    cols = [r[1] for r in cur.execute("PRAGMA table_info(%s)" % t)]
    n = cur.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]
    print("\n==", t, "rows=", n)
    print("  cols:", cols)
