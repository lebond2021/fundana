import sqlite3, json, sys
p = sys.argv[1]
immutable = "1" if (len(sys.argv) > 2 and sys.argv[2] == "immutable") else "0"
uri = f"file:{p}?mode=ro" + ("&immutable=1" if immutable == "1" else "")
con = sqlite3.connect(uri, uri=True)
cur = con.cursor()
out = {"db_path": p, "immutable": immutable}
def q(sql, args=()):
    c = cur.execute(sql, args)
    cols = [d[0] for d in c.description] if c.description else []
    return [dict(zip(cols, r)) for r in c.fetchall()]
out["integrity_check"] = [r[0] for r in cur.execute("PRAGMA integrity_check")]
out["quick_check"] = [r[0] for r in cur.execute("PRAGMA quick_check")]
out["page_count"] = cur.execute("PRAGMA page_count").fetchone()[0]
out["freelist"] = cur.execute("PRAGMA freelist_count").fetchone()[0]
out["journal_mode"] = cur.execute("PRAGMA journal_mode").fetchone()[0]
out["schema_migration"] = [r[0] for r in cur.execute("SELECT version FROM schema_migration ORDER BY version")]
out["publication_top"] = q("SELECT generation, publication_id, run_id, revision_path, created_at, status, nav_as_of FROM publication ORDER BY generation DESC LIMIT 3")
names = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
out["table_count"] = len(names)
counts = {}
for t in ["screen_run","screen_pick","run","publication","raw_object","source_state","run_context","universe_scope","nav_cross_check","fetch_log"]:
    if t in names:
        counts[t] = cur.execute('SELECT COUNT(*) FROM "%s"' % t).fetchone()[0]
out["counts"] = counts
out["has_run_context"] = "run_context" in names
out["has_universe_scope"] = "universe_scope" in names
if "run_context" in names:
    out["run_context_cols"] = [r[1] for r in cur.execute("PRAGMA table_info(run_context)")]
    out["run_context_rows"] = q("SELECT business_date, run_id, nav_as_of, metric_as_of, universe_size, coverage_pct, created_at FROM run_context ORDER BY business_date DESC LIMIT 5")
    try:
        out["run_context_screen_run_id_nonnull"] = cur.execute("SELECT COUNT(*) FROM run_context WHERE screen_run_id IS NOT NULL").fetchone()[0]
    except sqlite3.OperationalError as e:
        out["run_context_screen_run_id_nonnull"] = "ERR: %s" % e
if "universe_scope" in names:
    out["universe_scope_dates"] = q("SELECT business_date, COUNT(*) n, SUM(included) inc FROM universe_scope GROUP BY business_date ORDER BY business_date DESC LIMIT 5")
if "nav_cross_check" in names:
    out["nav_cross_check_cols"] = [r[1] for r in cur.execute("PRAGMA table_info(nav_cross_check)")]
out["latest_screen_runs"] = q("SELECT run_id, status, nav_as_of, created_at FROM screen_run ORDER BY run_id DESC LIMIT 5")
out["latest_publication_all"] = q("SELECT generation, publication_id, run_id, created_at FROM publication ORDER BY generation DESC LIMIT 6")
print(json.dumps(out, ensure_ascii=False, indent=1))
