
# -*- coding: utf-8 -*-
"""P1 前瞻取证：matured 24,581→22,903 分解 + 30d 回撤/路径 + 60 交易日非重叠窗口（只读）。"""
import sqlite3, json, itertools, statistics as st
from collections import Counter, defaultdict
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
print("obs cols:", [d[1] for d in c.execute("PRAGMA table_info(forward_observation)")])
print("cohort cols:", [d[1] for d in c.execute("PRAGMA table_info(forward_cohort)")])
print("cfg cols:", [d[1] for d in c.execute("PRAGMA table_info(forward_config)")] if c.execute("SELECT name FROM sqlite_master WHERE name='forward_config'").fetchone() else "no forward_config")
co = [dict(r) for r in c.execute("SELECT * FROM forward_cohort ORDER BY created_at")]
print("cohorts", len(co))
for r in co:
    m = c.execute("SELECT count(*) FROM forward_observation WHERE cohort_id=? AND status='matured'", (r["cohort_id"],)).fetchone()[0]
    nr = c.execute("SELECT count(*) FROM forward_observation WHERE cohort_id=? AND status='not_ready'", (r["cohort_id"],)).fetchone()[0]
    print(r["cohort_id"], r["business_date"], r.get("is_revision"), r.get("revision_of"), "matured", m, "not_ready", nr)
print("status x horizon:", [tuple(x) for x in c.execute("SELECT status,horizon_days,count(*) FROM forward_observation GROUP BY 1,2 ORDER BY 2,1")])
print("reason top:", [tuple(x) for x in c.execute("SELECT reason_code,count(*) FROM forward_observation WHERE status='not_ready' GROUP BY 1 ORDER BY 2 DESC LIMIT 8")])
print("mdd sample cols:", [tuple(x) for x in c.execute("SELECT mdd_dec,total_return_pct,n_obs,max_gap_days,start_lag_days,start_date,end_date FROM forward_observation WHERE status='matured' LIMIT 3")])
