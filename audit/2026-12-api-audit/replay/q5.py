import sqlite3, json
c=sqlite3.connect('/app/var/db/fundana.db'); c.row_factory=sqlite3.Row
print('--- screen_batch recent')
for row in c.execute("select batch_id,anchor_business_date,frozen_at,status,screen_contract,baseline_run_id from screen_batch order by batch_id desc limit 8"):
    print(dict(row))
print('--- thresholds for daily-2026-12-07-v11')
for row in c.execute("select scope,metric,enter_value,exit_value,n,quantile from screen_threshold where batch_id='daily-2026-12-07-v11' order by scope,metric"):
    print(dict(row))
print('--- count by scope')
for row in c.execute("select scope,count(*) n from screen_threshold where batch_id='daily-2026-12-07-v11' group by scope"):
    print(dict(row))
