
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
c.execute("BEGIN")
q=lambda s,p=(): [dict(r) for r in c.execute(s,p).fetchall()]
one=lambda s,p=(): (lambda r: r[0] if r is not None else None)(c.execute(s,p).fetchone())
SNAP="o.cohort_id IN (SELECT cohort_id FROM forward_cohort WHERE created_at < '2026-12-12T00:00:00+08:00')"
BASE=f"""
WITH mm AS (SELECT cohort_id,fcode,COUNT(*) m FROM forward_member GROUP BY 1,2),
rev AS (SELECT cohort_id,fcode,horizon_days,prev_status,prev_value FROM forward_observation_revision WHERE prev_status IS NOT NULL),
base AS (
  SELECT o.cohort_id,o.fcode,o.horizon_days,o.status,o.reason_code,o.computed_at,mm.m,
         CASE WHEN rev.prev_status IS NOT NULL THEN rev.prev_status ELSE o.status END AS status_asof,
         CASE WHEN rev.prev_value IS NOT NULL THEN COALESCE(json_extract(rev.prev_value,'$.reason_code'),o.reason_code) ELSE o.reason_code END AS reason_asof
  FROM forward_observation o JOIN mm ON mm.cohort_id=o.cohort_id AND mm.fcode=o.fcode
  LEFT JOIN rev ON rev.cohort_id=o.cohort_id AND rev.fcode=o.fcode AND rev.horizon_days=o.horizon_days
  WHERE {SNAP}
)"""
tot=dict(q(f"""{BASE} SELECT SUM(CASE WHEN status_asof='matured' THEN 1 ELSE 0 END) matured_stock,
 SUM(CASE WHEN status_asof='matured' THEN m ELSE 0 END) matured_grid,
 SUM(CASE WHEN status_asof='not_ready' THEN 1 ELSE 0 END) nr_stock,
 SUM(CASE WHEN status_asof='not_ready' THEN m ELSE 0 END) nr_grid,
 SUM(CASE WHEN status_asof='unverifiable' THEN 1 ELSE 0 END) unv_stock,
 COUNT(*) stock, SUM(m) grid FROM base""")[0])
ct=q(f"""{BASE} SELECT horizon_days,status_asof status,COALESCE(reason_asof,'(none)') reason_code,
 COUNT(*) stock_rows,SUM(m) grid_rows,SUM(CASE WHEN m>1 THEN m-1 ELSE 0 END) extra
 FROM base GROUP BY 1,2,3 ORDER BY 1,2,3""")
print(json.dumps({'asof_totals':tot,'asof_cross_tab':ct},ensure_ascii=False,indent=1))
