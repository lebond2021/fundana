import json, sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
q = """
SELECT m.fcode, m.period_days, m.end_date, m.total_return_pct AS new_v,
       i.total_return_pct AS old_v, m.event_rows, m.events_applied
FROM fund_metric m
JOIN fund_metric_invalid i
  ON i.fcode=m.fcode AND i.period_days=m.period_days AND i.end_date=m.end_date
WHERE i.invalid_at >= '2026-12-13T17:4' AND m.end_date='2026-12-11'
"""
rows = [dict(r) for r in c.execute(q)]
big = [r for r in rows if r["old_v"] is not None and abs(r["new_v"] - r["old_v"]) > 0.01]
big.sort(key=lambda r: -abs(r["new_v"] - r["old_v"]))
print(json.dumps({"compared": len(rows), "changed_gt_0_01pp": len(big),
                  "top": big[:25]}, ensure_ascii=False, indent=1))
