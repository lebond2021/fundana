import json, sqlite3
conn=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); conn.row_factory=sqlite3.Row
q=lambda s,a=(): [dict(r) for r in conn.execute(s,a)]
out={}
out["metric_rows"]=q("select formula_contract, count(*) n from fund_metric group by formula_contract")
out["risk_flags"]=q("""select risk_estimable, mdd_observed_only, count(*) n from fund_metric
   where period_days=365 group by 1,2""")
out["reason_top"]=q("""select risk_estimable_reason, count(*) n from fund_metric
   where period_days=365 and risk_estimable_reason is not null group by 1 order by n desc limit 8""")
out["gap_stats"]=q("""select round(min(max_gap_days),2) mn, round(max(max_gap_days),2) mx,
   round(avg(max_gap_days),2) av, sum(case when max_gap_days>5 then 1 else 0 end) gt5
   from fund_metric where period_days=365""")
out["freq_stats"]=q("""select round(avg(obs_freq_days),3) av, sum(case when obs_freq_days>2.5 then 1 else 0 end) gt25
   from fund_metric where period_days=365""")
out["daily_end_date"]=q("""select count(*) n, sum(case when end_date is null then 1 else 0 end) nulls,
   min(end_date) mn, max(end_date) mx from fund_metric_daily""")
print(json.dumps(out, ensure_ascii=False, indent=1))