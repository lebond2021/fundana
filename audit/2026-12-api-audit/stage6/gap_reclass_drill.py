import json, sqlite3
from datetime import datetime, timedelta, timezone
CN = timezone(timedelta(hours=8))
DB = "/app/var/db/fundana.db"
conn = sqlite3.connect(DB, timeout=60)
conn.row_factory = sqlite3.Row
from fundana import ops_health

out = {"note": "drill volume fundana-p62 (production copy); next_attempt_at reset to NULL before simulation so the run is reproducible"}
conn.execute("UPDATE nav_gap_queue SET next_attempt_at=NULL WHERE resolved_at IS NULL AND gave_up_at IS NULL")
conn.commit()

now = datetime.now(CN)
bd = (now - timedelta(days=1)).date().isoformat()
rec = ops_health.refresh_gap_states(conn, as_of=bd)
out["reclass_as_of"] = bd
out["reclass"] = rec
out["states"] = [dict(r) for r in conn.execute(
  "SELECT reason, schedule_class, gap_state, COUNT(*) n FROM nav_gap_queue"
  " WHERE resolved_at IS NULL GROUP BY 1,2,3 ORDER BY 1,2,3")]
out["stats_before"] = ops_health.gap_stats(conn)
now_s = now.isoformat(timespec="seconds")
out["old_order_top200"] = [dict(r) for r in conn.execute(
  "SELECT reason, COUNT(*) n FROM (SELECT reason FROM nav_gap_queue"
  " WHERE resolved_at IS NULL AND gave_up_at IS NULL"
  " AND (next_attempt_at IS NULL OR next_attempt_at <= ?)"
  " ORDER BY priority, gap_date, attempts, fcode LIMIT 200) GROUP BY reason", (now_s,))]
now0 = now + timedelta(days=3)
served, rounds = {}, []
for i in range(6):
    plan = ops_health.plan_gaps(conn, 200, now=now0 + timedelta(minutes=i))
    per = {}
    for r in plan["picked"]:
        per[r["reason"]] = per.get(r["reason"], 0) + 1
        served[r["reason"]] = served.get(r["reason"], 0) + 1
        conn.execute("UPDATE nav_gap_queue SET next_attempt_at=? WHERE fcode=? AND gap_date=?",
                     ((now0 + timedelta(days=1)).isoformat(timespec="seconds"), r["fcode"], r["gap_date"]))
    rounds.append({"round": i+1, "eligible": plan["eligible"], "picked": len(plan["picked"]),
                   "by_reason": per, "quota": plan["quota"], "skipped_states": plan["skipped_states"]})
conn.commit()
out["rounds"] = rounds
out["served_total"] = served
out["served_sum"] = sum(served.values())
out["stats_after"] = ops_health.gap_stats(conn)
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
conn.close()
