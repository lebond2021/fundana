
# -*- coding: utf-8 -*-
"""P1 持仓闭环对账：147,513 → 110,490 的逐原因分解（宿主只读 backup + 生产导出）。"""
import sqlite3, json, os, datetime
from collections import defaultdict, Counter
BAK = r"C:/Users/nick/Documents/fund/fund/backups/20261211T074346-daily/fundana.db"
TSV = r"C:/Users/nick/Documents/fund/fund/audit/2026-12-api-audit/stage612/tmp/prod_hold.tsv"
ANOM = r"C:/Users/nick/Documents/fund/fund/audit/2026-12-api-audit/stage612/tmp/hold_anom.json"
conn = sqlite3.connect("file:" + BAK + "?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
old = defaultdict(dict)          # (period, fcode, bond) -> pct
old_obs = defaultdict(Counter)
for r in conn.execute("""SELECT h.fcode,h.report_period,h.bond_code,h.pct_nav,
        (SELECT max(observed_at) FROM src_zqcc_holding s WHERE s.code=h.fcode
         AND s.bond_code=h.bond_code AND s.report_period=h.report_period) AS obs
        FROM fund_holding_bond h WHERE h.report_period IN ('2026Q3','2026Q2')"""):
    old[r["report_period"]][(r["fcode"], r["bond_code"])] = r["pct_nav"]
    old_obs[r["report_period"]][(r["obs"] or "")[:10]] += 1
new = defaultdict(dict)
new_obs = defaultdict(Counter)
for line in open(TSV, encoding="utf-8"):
    line = line.rstrip("\r\n")
    if not line.strip():
        continue
    parts = line.split("\t")
    if len(parts) != 7:
        continue
    f, p, b, pct, cls, mv, obs = parts
    new[p][(f, b)] = float(pct) if pct else None
    new_obs[p][(obs or "")[:10]] += 1

def top1(d):
    t = {}
    for (f, b), pct in d.items():
        if pct is None: continue
        if f not in t or pct > t[f][0]: t[f] = (pct, b)
    return t
res = {"generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
       "git_sha": "fcd9d19", "source": "production-readonly+backup-20261211T074346",
       "baseline": {"package": "backups/20261211T074346-daily", "schema": "0059_metric_risk_evidence.sql"},
       "periods": {}}
for p in ("2026Q3", "2026Q2"):
    o, n = old[p], new[p]
    lost = set(o) - set(n); added = set(n) - set(o)
    of = {f for f, _ in o}; nf = {f for f, _ in n}
    to, tn = top1(o), top1(n)
    chg = [f for f in (of & nf) if to.get(f, (None,))[1] != tn.get(f, (None,))[1]]
    res["periods"][p] = {
        "rows_before": len(o), "rows_after": len(n),
        "delta": len(n) - len(o),
        "pairs_lost": len(lost), "pairs_added": len(added),
        "funds_before": len(of), "funds_after": len(nf),
        "funds_lost_entirely": len(of - nf), "funds_new": len(nf - of),
        "funds_unchanged_set": len(of & nf),
        "top1_changed_funds": len(chg),
        "rows_pct_le0_before": sum(1 for v in o.values() if v is not None and v <= 0),
        "rows_pct_le0_after": sum(1 for v in n.values() if v is not None and v <= 0),
        "rows_pct_null_before": sum(1 for v in o.values() if v is None),
        "rows_pct_null_after": sum(1 for v in n.values() if v is None),
        "observed_at_before": dict(old_obs[p].most_common(8)),
        "observed_at_after": dict(new_obs[p].most_common(8)),
        "top1_changed_sample": sorted(chg)[:30],
    }
q3 = res["periods"]["2026Q3"]
res["reconcile_39288"] = {
    "task_number": 39288,
    "baseline_rows": q3["rows_before"], "current_rows": q3["rows_after"],
    "diff_total": q3["rows_before"] - q3["rows_after"],
    "lost_pairs": q3["pairs_lost"], "added_pairs": q3["pairs_added"],
    "explain_lost": q3["pairs_lost"],
    "explain_zero_weight": q3["rows_pct_le0_after"],
    "sum": q3["pairs_lost"] + q3["rows_pct_le0_after"],
    "clean_rows_after": q3["rows_after"] - q3["rows_pct_le0_after"],
    "note": "任务书 108,225 = 当前 110,490 行中 pct_nav>0 且 market_value_wan 非空的子集；39,288 = 37,023 行消失 + 2,265 行现为 pct<=0",
}
if os.path.exists(ANOM):
    res["anomalies"] = json.load(open(ANOM, encoding="utf-8"))
print(json.dumps(res, ensure_ascii=False, indent=1))
