
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
q=lambda s,p=(): [dict(r) for r in c.execute(s,p).fetchall()]
print('== run rows 12-11..12-13')
for r in q("""SELECT run_id,mode,status,started_at,finished_at,config_hash,code_version FROM run
  WHERE started_at>='2026-12-11T20:00' ORDER BY started_at"""):
    print(' ',r)
print('== run_stage forward for those runs')
for r in q("""SELECT run_id,stage,ok,started_at,finished_at,detail FROM run_stage
  WHERE started_at>='2026-12-11T20:00' ORDER BY started_at"""):
    print(' ',r)
