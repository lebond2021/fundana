import json, sqlite3
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
out = {}
out["total_365"] = c.execute("select count(*) from fund_metric where period_days=365").fetchone()[0]
rows = c.execute("""select mdd_observed_only, risk_estimable,
  sum(case when risk_estimable_reason like '%dropped_obs%' then 1 else 0 end) as dropped,
  sum(case when risk_estimable_reason like '%max_gap%' then 1 else 0 end) as gap,
  sum(case when risk_estimable_reason like '%low_freq%' then 1 else 0 end) as lowfreq,
  count(*) as n from fund_metric where period_days=365 group by mdd_observed_only, risk_estimable""").fetchall()
out["buckets"] = [dict(r) for r in rows]
out["reason_top"] = [dict(r) for r in c.execute("""select risk_estimable_reason as r, count(*) n
  from fund_metric where period_days=365 and risk_estimable_reason is not null
  group by r order by n desc limit 8""").fetchall()]
out["max_gap_dist"] = [dict(r) for r in c.execute("""select case
   when max_gap_days<=4 then '<=4'
   when max_gap_days<=11 then '5-11'
   when max_gap_days<=15 then '12-15'
   when max_gap_days<=30 then '16-30' else '>30' end as bucket, count(*) n
  from fund_metric where period_days=365 group by bucket order by bucket""").fetchall()]
out["obs_freq_dist"] = [dict(r) for r in c.execute("""select case
   when obs_freq_days<=1.6 then 'daily'
   when obs_freq_days<=2.5 then 'near_daily'
   when obs_freq_days<=8.5 then 'weekly' else 'sparse' end as bucket, count(*) n
  from fund_metric where period_days=365 group by bucket order by bucket""").fetchall()]
out["by_style"] = [dict(r) for r in c.execute("""select s.style_code, count(*) n,
   sum(case when m.mdd_observed_only=1 then 1 else 0 end) observed_only
  from fund_metric m join fund_style s on s.fcode=m.fcode
  where m.period_days=365 group by s.style_code order by n desc""").fetchall()]
print(json.dumps(out, ensure_ascii=False, indent=1))