import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
def q(sql, *a):
    return [dict(r) for r in c.execute(sql, a)]
out = {}
out['snap_cols'] = [r[1] for r in c.execute("PRAGMA table_info(src_snapshot_status)")]
out['snap_sample'] = q("select * from src_snapshot_status where business_date='2026-12-08' limit 3")
out['nav_source_dist'] = q("select nav_source, count(*) n, min(nav_date) mn, max(nav_date) mx from fund_nav_daily where nav_date>='2026-11-01' group by nav_source order by n desc limit 12")
out['nav_dates'] = q("select nav_date, count(*) n, count(distinct nav_source) srcs from fund_nav_daily where nav_date>='2026-11-25' group by nav_date order by nav_date desc")
out['cross_1208'] = q("select status, count(*) n from nav_cross_check where business_date='2026-12-08' group by status")
out['cross_cols'] = [r[1] for r in c.execute("PRAGMA table_info(nav_cross_check)")]
out['snap_rows_1208'] = q("select count(*) n from src_snapshot_status where business_date='2026-12-08'")
out['raw_tables'] = q("select name from sqlite_master where type='table' and (name like '%raw%' or name like '%evidence%')")
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
