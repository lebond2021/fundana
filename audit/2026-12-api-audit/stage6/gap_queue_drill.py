"""Stage 6.1 §五 隔离验证：把生产 2,096 条未解决缺口导进独立库，
重算披露日历状态、跑分类配额消费，并对比旧 ORDER BY 的分配结果。

只读生产（mode=ro）；独立库写在挂载的 /out 下，不碰生产卷。
"""
import json
import os
import sqlite3
from datetime import datetime

PROD = "/app/var/db/fundana.db"
OUT = "/out/gapdrill.db"
ASOF = "2026-12-08"
LIMIT = int(os.environ.get("LIMIT", "500"))

DDL = """
CREATE TABLE fund(fcode TEXT PRIMARY KEY, estab_date TEXT, first_seen_date TEXT,
                  fund_status TEXT, type_text TEXT);
CREATE TABLE fund_nav_daily(fcode TEXT, nav_date TEXT, unit_nav REAL,
                            acc_nav REAL, primary key(fcode, nav_date));
CREATE TABLE nav_gap_queue(
  fcode TEXT NOT NULL, gap_date TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
  first_seen_at TEXT, last_attempt_at TEXT, last_status TEXT, resolved_at TEXT,
  reason TEXT, priority INTEGER NOT NULL DEFAULT 100, next_attempt_at TEXT,
  gave_up_at TEXT, context_id TEXT, schedule_class TEXT, gap_state TEXT,
  state_reason TEXT, state_checked_at TEXT, PRIMARY KEY(fcode, gap_date));
"""

src = sqlite3.connect("file:%s?mode=ro" % PROD, uri=True)
src.row_factory = sqlite3.Row
gaps = [dict(r) for r in src.execute(
    "SELECT fcode, gap_date, attempts, first_seen_at, reason, priority,"
    " next_attempt_at, gave_up_at FROM nav_gap_queue WHERE resolved_at IS NULL")]
codes = sorted({g["fcode"] for g in gaps})
marks = ",".join("?" * len(codes))
meta = {r["fcode"]: dict(r) for r in src.execute(
    "SELECT fcode, estab_date, first_seen_date, fund_status, type_text FROM fund"
    " WHERE fcode IN (%s)" % marks, codes)}
navs = {}
for r in src.execute(
        "SELECT fcode, nav_date, unit_nav, acc_nav FROM fund_nav_daily"
        " WHERE nav_date<=? AND nav_date>=? AND unit_nav IS NOT NULL"
        " AND fcode IN (%s) ORDER BY fcode, nav_date" % marks,
        (ASOF, "2026-06-01", *codes)):
    navs.setdefault(r["fcode"], []).append((r["nav_date"], r["unit_nav"], r["acc_nav"]))
src.close()

if os.path.exists(OUT):
    os.remove(OUT)
dst = sqlite3.connect(OUT)
dst.row_factory = sqlite3.Row
dst.executescript(DDL)
for code, m in meta.items():
    dst.execute("INSERT INTO fund VALUES(?,?,?,?,?)",
                (code, m["estab_date"], m["first_seen_date"], m["fund_status"],
                 m["type_text"]))
for code, rows in navs.items():
    dst.executemany("INSERT OR REPLACE INTO fund_nav_daily VALUES(?,?,?,?)",
                    [(code, d, v, a) for d, v, a in rows])
dst.executemany(
    "INSERT INTO nav_gap_queue(fcode, gap_date, attempts, first_seen_at, reason,"
    " priority, next_attempt_at, gave_up_at) VALUES(?,?,?,?,?,?,?,?)",
    [(g["fcode"], g["gap_date"], g["attempts"], g["first_seen_at"], g["reason"],
      g["priority"], g["next_attempt_at"], g["gave_up_at"]) for g in gaps])
dst.commit()

from fundana import ops_health  # noqa: E402

res = {"as_of": ASOF, "limit": LIMIT, "source_open_gaps": len(gaps),
       "codes": len(codes), "nav_rows": sum(len(v) for v in navs.values())}
cal = ops_health.refresh_gap_states(dst, as_of=ASOF)
res["calendar"] = cal
res["stats_after_calendar"] = ops_health.gap_stats(dst)

plan = ops_health.plan_gaps(dst, LIMIT)
res["plan"] = {"quota": plan["quota"], "used": plan["used"],
               "eligible": plan["eligible"], "skipped_states": plan["skipped_states"],
               "open_by_reason": plan["by_reason_open"]}
picked_reason = {}
for r in plan["picked"]:
    picked_reason[r["reason"]] = picked_reason.get(r["reason"], 0) + 1
res["plan"]["picked_by_reason"] = picked_reason

# 旧行为对照：原始 ORDER BY priority, gap_date, attempts, fcode LIMIT 500
stamp = datetime.now().isoformat(timespec="seconds")
old = [dict(r) for r in dst.execute(
    "SELECT reason FROM nav_gap_queue WHERE resolved_at IS NULL AND gave_up_at IS NULL"
    " AND (next_attempt_at IS NULL OR next_attempt_at <= ?)"
    " ORDER BY priority, gap_date, attempts, fcode LIMIT ?", (stamp, LIMIT))]
old_by = {}
for r in old:
    old_by[r["reason"]] = old_by.get(r["reason"], 0) + 1
res["legacy_selection"] = {"total": len(old), "by_reason": old_by}

# 模拟 3 轮消费：每轮只把被选中的行 attempts+1、写 24h 退避，看历史缺口是否每轮都进得来
rounds = []
for i in range(3):
    p = ops_health.plan_gaps(dst, LIMIT)
    by = {}
    for r in p["picked"]:
        by[r["reason"]] = by.get(r["reason"], 0) + 1
    rounds.append({"round": i + 1, "picked": len(p["picked"]), "by_reason": by})
    stamp = datetime.now().isoformat(timespec="seconds")
    for r in p["picked"]:
        dst.execute("UPDATE nav_gap_queue SET attempts=attempts+1,"
                    " next_attempt_at=datetime('now','+1 day')"
                    " WHERE fcode=? AND gap_date=?", (r["fcode"], r["gap_date"]))
    dst.commit()
res["simulated_rounds"] = rounds
res["open_after"] = ops_health.gap_stats(dst)["open"]
print(json.dumps(res, ensure_ascii=False, indent=1))
