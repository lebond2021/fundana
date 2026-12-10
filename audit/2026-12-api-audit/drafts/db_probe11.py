
import sqlite3, json
c = sqlite3.connect("/app/var/db/fundana.db")
c.row_factory = sqlite3.Row
def q(s,p=()): return [dict(r) for r in c.execute(s,p)]
print("== recent daily runs ==")
for r in q("SELECT run_id,kind,status,notes,started_at,finished_at FROM run ORDER BY started_at DESC LIMIT 12"):
    print(r)
print("== recent screen_run ==")
for r in q("SELECT run_id,business_date,batch_id,nav_as_of,metric_as_of,freshness_status,status,universe_count,published_count,created_at FROM screen_run ORDER BY created_at DESC LIMIT 6"):
    print(r)
print("== publication_attempt ==")
for r in q("SELECT * FROM publication_attempt ORDER BY started_at DESC LIMIT 8"):
    print(r)
print("== publication ==")
for r in q("SELECT generation,revision_id,screen_run_id,created_at FROM publication ORDER BY generation DESC LIMIT 5"):
    print(r)
print("== nav_cross_check recent ==")
for r in q("SELECT * FROM nav_cross_check ORDER BY business_date DESC LIMIT 6"):
    print(r)
