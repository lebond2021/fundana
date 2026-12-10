import json
import sqlite3
import sys

c = sqlite3.connect("file:%s?mode=ro" % sys.argv[1], uri=True)
c.row_factory = sqlite3.Row
cols = [r[1] for r in c.execute("PRAGMA table_info(run_stage)")]
run = c.execute("SELECT * FROM run WHERE run_id LIKE '%daily-81686b%'").fetchone()
stages = []
if run:
    for r in c.execute("SELECT * FROM run_stage WHERE run_id=? ORDER BY rowid", (run["run_id"],)):
        d = dict(r)
        detail = d.get("detail") or d.get("detail_json") or ""
        stages.append((d.get("stage"), d.get("status"), str(detail)[:200]))
out = {"run_stage_cols": cols, "run": dict(run) if run else None, "stages": stages}
print(json.dumps(out, ensure_ascii=False, indent=1)[:7000])
