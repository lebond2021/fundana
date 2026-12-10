
import sqlite3, json, sys
from collections import defaultdict
db = sys.argv[1]
c = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
c.row_factory = sqlite3.Row
out = {}
# 1) 连续交易日数值完全相同的真实频率（近 10 个交易日）
rows = c.execute("SELECT fcode, nav_date, unit_nav FROM fund_nav_daily WHERE nav_date >= '2026-11-20' ORDER BY fcode, nav_date").fetchall()
by = defaultdict(list)
for r in rows:
    by[r["fcode"]].append((r["nav_date"], r["unit_nav"]))
funds = len(by)
pairs_eq = 0
pairs_all = 0
funds_with_eq = 0
max_run_hist = defaultdict(int)
for f, seq in by.items():
    run = 1
    best = 1
    hit = False
    for i in range(1, len(seq)):
        pairs_all += 1
        if seq[i][1] is not None and seq[i][1] == seq[i-1][1]:
            pairs_eq += 1
            run += 1
            hit = True
            best = max(best, run)
        else:
            run = 1
    if hit:
        funds_with_eq += 1
    max_run_hist[best] += 1
out["consecutive_equal"] = {
    "funds": funds, "adjacent_pairs": pairs_all, "equal_pairs": pairs_eq,
    "equal_pair_pct": round(100.0*pairs_eq/pairs_all, 3) if pairs_all else None,
    "funds_with_equal_pair": funds_with_eq,
    "max_run_hist": {str(k): v for k, v in sorted(max_run_hist.items())},
}
# 2) suspected 行的证据强度：value_a 精确命中多少个不同日期
sus = c.execute("SELECT fcode, value_a, date_a, business_date FROM nav_cross_check"
                " WHERE business_date='2026-12-08' AND date_class='date_shift_suspected'"
                " AND field='unit_nav'").fetchall()
multi = 0
single = 0
zero = 0
samples = []
for r in sus:
    ds = [x[0] for x in c.execute("SELECT nav_date FROM fund_nav_daily WHERE fcode=? AND unit_nav=?"
                                  " AND nav_date >= '2026-09-01'", (r["fcode"], r["value_a"]))]
    n = len(set(ds))
    if n == 0: zero += 1
    elif n == 1: single += 1
    else:
        multi += 1
        if len(samples) < 5: samples.append({"fcode": r["fcode"], "value": r["value_a"], "dates": sorted(set(ds))})
out["suspected_evidence"] = {"rows": len(sus), "single_date": single, "multi_date": multi,
                             "no_match": zero, "multi_samples": samples}
# 3) 日期字段 vs 数值：stale_snapshot / mismatch 计数
out["status_counts"] = {r["status"]: r["n"] for r in c.execute(
    "SELECT status, COUNT(*) n FROM nav_cross_check WHERE business_date='2026-12-08'"
    " AND field='unit_nav' AND batch_id LIKE 'daily-%' GROUP BY status")}
out["class_counts"] = {r["date_class"]: r["n"] for r in c.execute(
    "SELECT date_class, COUNT(*) n FROM nav_cross_check WHERE business_date='2026-12-08'"
    " AND field='unit_nav' AND batch_id LIKE 'daily-%' GROUP BY date_class")}
print("STATS_JSON " + json.dumps(out, ensure_ascii=False, default=str))
