"""Stage 6.1 §四/§五 影子计算：披露日历 + 缺口状态分类（只读生产）。

用法（容器内）：
    docker exec -i fundana-api python - < stage6/disclosure_shadow.py > out.json

硬约束：以 mode=ro 打开生产库，只读；不写库、不改配置。
"""
import json
import os
import sqlite3
import sys

from fundana import navcadence as disclosure
from fundana import universe
from fundana.config import load_config

# 工作树挂到 /w、生产卷挂到 /app/var 时，配置根必须显式给 /app；
# 直接用容器内代码跑时 FUNDANA_ROOT 为空，走默认 ROOT。
cfg = load_config(os.environ.get("FUNDANA_ROOT") or None)
conn = sqlite3.connect("file:%s?mode=ro" % cfg.db_path, uri=True)
conn.row_factory = sqlite3.Row
BD = "2026-12-08"
ASOF = "2026-12-08"

res = {"business_date": BD, "as_of": ASOF, "db_mode": "ro"}

ev = disclosure.evaluate(conn, cfg, BD, as_of=ASOF)
res["evaluate"] = ev

ev60 = disclosure.evaluate(conn, cfg, BD, as_of=ASOF, lookback_days=60)
res["evaluate_60d"] = {"classes": ev60["classes"], "coverage": ev60["coverage"],
                       "weekly_justification": ev60["weekly_justification"]}

pools = universe.build_pools(conn, cfg, BD)
codes = [r[0] for r in conn.execute(
    "SELECT DISTINCT fcode FROM nav_gap_queue WHERE resolved_at IS NULL")]
hist = disclosure.load_histories(conn, codes, ASOF, 180)
meta = disclosure.load_meta(conn, codes)
cls_cache = {}
for code in codes:
    m = meta.get(code) or {}
    cls_cache[code] = disclosure.classify(
        hist.get(code, []), ASOF, active=str(m.get("fund_status") or "active") == "active",
        estab=m.get("estab_date"), first_seen=m.get("first_seen_date"))

rows = []
for r in conn.execute(
        "SELECT fcode, gap_date, reason, priority, attempts, gave_up_at"
        " FROM nav_gap_queue WHERE resolved_at IS NULL ORDER BY reason, gap_date"):
    c = cls_cache.get(r["fcode"]) or {"schedule_class": disclosure.UNKNOWN_SCHEDULE,
                                      "last_nav_date": None,
                                      "median_gap_natural": None}
    exp = disclosure.expected_next(c["schedule_class"], c["last_nav_date"],
                                   c.get("median_gap_natural"),
                                   c.get("cadence_weekday"))
    state = disclosure.gap_state(c["schedule_class"], r["gap_date"],
                                 c["last_nav_date"], exp, ASOF,
                                 c.get("median_gap_natural"),
                                 c.get("cadence_weekday"), c.get("reason"),
                                 hist.get(r["fcode"]) or [])
    rows.append({"fcode": r["fcode"], "gap_date": r["gap_date"],
                 "reason": r["reason"], "priority": r["priority"],
                 "attempts": r["attempts"], "gave_up": bool(r["gave_up_at"]),
                 "schedule_class": c["schedule_class"], "state": state})

agg, agg2 = {}, {}
for r in rows:
    agg[(r["reason"], r["state"])] = agg.get((r["reason"], r["state"]), 0) + 1
    agg2[(r["reason"], r["schedule_class"], r["state"])] = agg2.get(
        (r["reason"], r["schedule_class"], r["state"]), 0) + 1
res["gap_states"] = {
    "total": len(rows),
    "by_reason_state": [{"reason": k[0], "state": k[1], "n": v}
                        for k, v in sorted(agg.items())],
    "by_reason_class_state": [{"reason": k[0], "schedule_class": k[1], "state": k[2], "n": v}
                              for k, v in sorted(agg2.items())],
    "by_reason": {},
    "state_totals": {},
}
for r in rows:
    res["gap_states"]["by_reason"][r["reason"]] = res["gap_states"]["by_reason"].get(r["reason"], 0) + 1
    res["gap_states"]["state_totals"][r["state"]] = res["gap_states"]["state_totals"].get(r["state"], 0) + 1

res["quota_preview"] = {}
for limit in (200, 500):
    taken = conn.execute(
        "SELECT reason, COUNT(*) FROM (SELECT reason FROM nav_gap_queue"
        " WHERE resolved_at IS NULL AND gave_up_at IS NULL"
        " AND (next_attempt_at IS NULL OR next_attempt_at <= ?)"
        " ORDER BY priority, gap_date, attempts, fcode LIMIT ?)"
        " GROUP BY reason", (ASOF + "T23:59:59+08:00", limit)).fetchall()
    res["quota_preview"]["limit_%d" % limit] = {r[0]: r[1] for r in taken}

json.dump(res, sys.stdout, ensure_ascii=False, indent=1, default=str)
