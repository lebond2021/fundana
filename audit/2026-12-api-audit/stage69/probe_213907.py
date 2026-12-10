import json, sqlite3
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
def cols(t):
    return [r[1] for r in c.execute(f"pragma table_info({t})")]
out = {'cols': {t: cols(t) for t in ('screen_pick','screen_decision','fund_metric_comparability','fusion_event')}}
out['nav'] = dict(c.execute("""select count(*) n, min(nav_date) mn, max(nav_date) mx,
 sum(case when growth_pct is null then 1 else 0 end) g_null,
 sum(case when acc_nav is null then 1 else 0 end) acc_null,
 sum(case when unit_nav is null then 1 else 0 end) unit_null
 from fund_nav_daily where fcode='213907'""").fetchone())
out['recent'] = [dict(r) for r in c.execute("select fcode,nav_date,unit_nav,acc_nav,growth_pct,nav_source,date_evidence from fund_nav_daily where fcode='213907' order by nav_date desc limit 5")]
print(json.dumps(out, ensure_ascii=False, default=str)[:4000])
