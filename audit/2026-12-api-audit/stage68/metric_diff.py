"""F-46/F-47 影响评估：同一批基金在新旧公式契约下的指标差异。

只读生产副本/生产库：fund_metric 按 (fcode, period_days, formula_contract) 存多版本，
换契约后旧行仍在，因此可以直接做同键对比，不必重跑旧公式。
样本：固定 seed 从"两个契约都有 365 行"的基金里抽 N 只（可复现）。
"""
import json
import random
import sqlite3
import sys

DB = sys.argv[1] if len(sys.argv) > 1 else "/app/var/db/fundana.db"
OLD = "fundana-risk-2026.11.6"
NEW = "fundana-risk-2026.12.1"
PERIOD = 365
N = int(sys.argv[2]) if len(sys.argv) > 2 else 150

conn = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
conn.row_factory = sqlite3.Row


def rows(contract):
    return {r["fcode"]: dict(r) for r in conn.execute(
        "SELECT fcode, annual_dec, vol_dec, mdd_dec, sharpe, sortino, calmar_dec,"
        " n_obs, total_return_pct, positive_ratio_pct, undefined_reasons_json, return_basis,"
        " basis_quality, return_span_days, dropped_obs"
        " FROM fund_metric WHERE period_days=? AND formula_contract=?",
        (PERIOD, contract))}


old = rows(OLD)
new = rows(NEW)
common = sorted(set(old) & set(new))
random.seed(20261210)
sample = random.sample(common, min(N, len(common)))


def delta(a, b):
    if a is None or b is None:
        return None
    return round(float(b) - float(a), 6)


fields = ("annual_dec", "vol_dec", "mdd_dec", "sharpe", "sortino", "calmar_dec")
summary = {f: {"n": 0, "abs_mean": 0.0, "max_abs": 0.0, "flip_sign": 0} for f in fields}
basis_count: dict[str, int] = {}
quality_count: dict[str, int] = {}
case_rows = []
for code in sample:
    a, b = old[code], new[code]
    for f in fields:
        d = delta(a.get(f), b.get(f))
        if d is None:
            continue
        s = summary[f]
        s["n"] += 1
        s["abs_mean"] += abs(d)
        s["max_abs"] = max(s["max_abs"], abs(d))
        if a.get(f) and b.get(f) and (float(a[f]) * float(b[f]) < 0):
            s["flip_sign"] += 1
    basis_count[str(b.get("return_basis"))] = basis_count.get(str(b.get("return_basis")), 0) + 1
    quality_count[str(b.get("basis_quality"))] = quality_count.get(str(b.get("basis_quality")), 0) + 1
    if len(case_rows) < 12:
        case_rows.append({"fcode": code,
                          "old": {k: a.get(k) for k in fields},
                          "new": {k: b.get(k) for k in fields},
                          "return_basis": b.get("return_basis"),
                          "basis_quality": b.get("basis_quality"),
                          "return_span_days": b.get("return_span_days"),
                          "dropped_obs": b.get("dropped_obs"),
                          "undefined_reasons": b.get("undefined_reasons_json")})
for f, s in summary.items():
    if s["n"]:
        s["abs_mean"] = round(s["abs_mean"] / s["n"], 6)

# 资格变化：新契约下 365 窗口 undefined 的比例
def _undef(row):
    txt = row.get("undefined_reasons_json") or ""
    return 1 if txt not in ("", "[]", "null") else 0


undef_old = sum(_undef(old[c]) for c in sample)
undef_new = sum(_undef(new[c]) for c in sample)
out = {"db": DB, "period_days": PERIOD, "old_contract": OLD, "new_contract": NEW,
       "old_rows": len(old), "new_rows": len(new), "common": len(common),
       "sample": len(sample), "seed": 20261210,
       "deltas": summary,
       "undefined_old": undef_old, "undefined_new": undef_new,
       "basis_counts": basis_count, "quality_counts": quality_count,
       "cases": case_rows}
print(json.dumps(out, ensure_ascii=False, indent=2))
