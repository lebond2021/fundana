import json, tempfile, time
from pathlib import Path
from fundana import ops_health
from tests.test_ops_health import _Cfg, _conn, _now, _ts
tmp = Path(tempfile.mkdtemp()); cfg=_Cfg(tmp); conn=_conn()
def run(rid, st, notes, started):
    conn.execute("INSERT INTO run(run_id,mode,status,started_at,finished_at,notes) VALUES(?, 'daily', ?, ?, ?, ?)", (rid, st, _ts(started), _ts(started+1), notes))
conn.commit()
run("r1","running","types=bond force=False trigger=auto",-60.0)
run("r0","skipped",'{"reason": "coverage_below_publish_threshold"}',-3600.0)
p = cfg.root/"var"/"state"/"scheduler-heartbeat.json"; p.parent.mkdir(parents=True, exist_ok=True)
p.write_text(json.dumps({"updated_at": time.time(), "last_outcome":"pending","last_status":"running","last_exit":0}), encoding="utf-8")
d = ops_health.snapshot(conn, cfg, now=_now())
print(json.dumps({"technical": d["technical"]["problems"], "sched": d["checks"]["scheduler"], "run": d["checks"]["run"]}, ensure_ascii=False)[:1200])
