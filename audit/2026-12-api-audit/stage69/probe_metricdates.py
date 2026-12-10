
import sqlite3, sys
sys.stdout.reconfigure(encoding="utf-8")
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
print("fund_metric 365d end_date 分布（最近6个）:")
for r in c.execute("select end_date, count(*) from fund_metric where period_days=365 group by 1 order by 1 desc limit 6"):
    print(" ", r)
print("fund_metric_daily as_of 分布:")
for r in c.execute("select as_of, count(*) from fund_metric_daily group by 1 order by 1 desc limit 5"):
    print(" ", r)
print("formula_contract:", list(c.execute("select formula_contract, count(*) from fund_metric where period_days=365 group by 1")))
