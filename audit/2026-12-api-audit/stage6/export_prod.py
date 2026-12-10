#!/usr/bin/env python
"""只读导出生产事实（供 Stage 6 影子比对）：分层抽样 + canonical 最新净值 + 缺口明细。

在 fundana-api 容器内以只读 URI 打开生产库执行，不写任何表。
"""
import json
import sqlite3

DB = "file:/app/var/db/fundana.db?mode=ro"
c = sqlite3.connect(DB, uri=True)
c.row_factory = sqlite3.Row


def rows(sql, *a):
    return [dict(r) for r in c.execute(sql, a)]


ctx = rows("SELECT * FROM run_context_v2 ORDER BY business_date DESC LIMIT 1")[0]
bd, nav_as_of = ctx["business_date"], ctx["nav_as_of"]

SAMPLE = {
    "screening": rows(
        "SELECT fcode FROM universe_scope_v2 WHERE context_id=? AND included=1 AND nav_on_date=1 "
        "ORDER BY ((CAST(fcode AS INTEGER)*2654435761) % 1009) LIMIT 25", ctx["context_id"]),
    "missing_on_as_of": rows(
        "SELECT fcode FROM universe_scope_v2 WHERE context_id=? AND included=1 AND nav_on_date=0 "
        "ORDER BY ((CAST(fcode AS INTEGER)*2654435761) % 1009) LIMIT 12", ctx["context_id"]),
    "never_nav": rows(
        "SELECT fcode FROM universe_scope_v2 WHERE context_id=? AND reason='no_nav_never' "
        "ORDER BY ((CAST(fcode AS INTEGER)*2654435761) % 1009) LIMIT 12", ctx["context_id"]),
    "historical_gap": rows(
        "SELECT q.fcode, q.gap_date, q.reason, q.attempts FROM nav_gap_queue q "
        "WHERE q.resolved_at IS NULL AND q.reason='historical_gap' AND q.gave_up_at IS NULL "
        "ORDER BY q.priority, q.gap_date DESC LIMIT 12"),
    "new_fund": rows(
        "SELECT fcode FROM universe_scope_v2 WHERE context_id=? AND reason IN "
        "('discovered_today','grace_new_fund') ORDER BY ((CAST(fcode AS INTEGER)*2654435761) % 1009) "
        "LIMIT 10", ctx["context_id"]),
}
# 货币基金（万份收益口径）与指数/ETF 各取几只，用于验证 nav_kind 与指数类行为
cols = [r[1] for r in c.execute("PRAGMA table_info(fund)")]
type_col = "type_text" if "type_text" in cols else ("type" if "type" in cols else None)
money = []
if type_col:
    money = rows("SELECT fcode FROM fund WHERE %s LIKE '%%货币%%' ORDER BY fcode LIMIT 6" % type_col)
SAMPLE["money_market"] = money

codes = []
for key, items in SAMPLE.items():
    for it in items:
        codes.append(it["fcode"])
codes = sorted(set(codes))

marks = ",".join("?" * len(codes))
canon = {r["fcode"]: r for r in rows(
    "SELECT f.fcode, f.nav_date, f.unit_nav, f.acc_nav, f.growth_pct, f.nav_source, "
    "f.raw_sha256 FROM fund_nav_daily f JOIN (SELECT fcode, MAX(nav_date) d FROM fund_nav_daily "
    "WHERE fcode IN (%s) GROUP BY fcode) m ON m.fcode=f.fcode AND m.d=f.nav_date" % marks, *codes)}

gaps = rows("SELECT fcode, gap_date, reason, attempts, last_status FROM nav_gap_queue "
            "WHERE resolved_at IS NULL AND fcode IN (%s) ORDER BY fcode, gap_date" % marks, *codes)

out = {"business_date": bd, "nav_as_of": nav_as_of, "context_id": ctx["context_id"],
       "universe_size": ctx["universe_size"], "covered": ctx["covered_on_as_of"],
       "coverage_pct": ctx["coverage_pct"], "sample": SAMPLE, "codes": codes,
       "canonical": canon, "gaps": gaps,
       "counts": {k: len(v) for k, v in SAMPLE.items()}}
print(json.dumps(out, ensure_ascii=False))
