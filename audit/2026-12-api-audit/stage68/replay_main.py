
# ===================== 回放主程序（拼接在 coverage_policy 源码之后执行） =====================
import json as _json
import sqlite3 as _sqlite3
import sys as _sys
import time as _time
from bisect import bisect_left, bisect_right
from datetime import date as _date

LIMIT = int(_sys.argv[1]) if len(_sys.argv) > 1 else 40
T0 = _time.time()


def log(msg):
    _sys.stderr.write("[replay %6.1fs] %s\n" % (_time.time() - T0, msg))
    _sys.stderr.flush()


conn = _sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = _sqlite3.Row
_ = navcadence, universe  # 已在 coverage_policy 顶部导入

try:
    from fundana.config import load_config
    cfg = load_config()
except Exception as exc:                                  # noqa: BLE001
    log("load_config 失败，退回默认 universe 参数: %s" % exc)

    class _Cfg:
        app = {"universe": {"grace_days": 90, "max_stale_days": 365}}

        def get(self, *keys, default=None):
            cur = self.app
            for k in keys:
                if not isinstance(cur, dict) or k not in cur:
                    return default
                cur = cur[k]
            return cur

    cfg = _Cfg()

dates = [str(r[0])[:10] for r in conn.execute(
    "SELECT DISTINCT nav_date FROM fund_nav_daily ORDER BY nav_date DESC LIMIT ?",
    (LIMIT,))]
dates.reverse()
log("回放窗口 %s .. %s (%d 个有净值的交易日)" % (dates[0], dates[-1], len(dates)))

# 一次性载入历史与元数据（PIT 由逐日切片保证）
hist = {}
for r in conn.execute("SELECT fcode, nav_date FROM fund_nav_daily"
                      " WHERE unit_nav IS NOT NULL ORDER BY fcode, nav_date"):
    hist.setdefault(str(r[0]), []).append(str(r[1])[:10])
meta = {}
for r in conn.execute("SELECT fcode, estab_date, first_seen_date, fund_status, type_text FROM fund"):
    meta[str(r["fcode"])] = dict(r)
log("载入 %d 只基金历史 / %d 条元数据" % (len(hist), len(meta)))

cols = {r[1] for r in conn.execute("PRAGMA table_info(fund_nav_daily)")}
ev_by_day = {}
if "date_evidence" in cols:
    for r in conn.execute("SELECT nav_date, fcode, COALESCE(date_evidence,'legacy')"
                          " FROM fund_nav_daily WHERE unit_nav IS NOT NULL"
                          " AND nav_date>=?", (dates[0],)):
        ev_by_day.setdefault(str(r[0])[:10], {})[str(r[1])] = str(r[2])
log("日期证据覆盖 %d 天" % len(ev_by_day))

# 日期异常率（口径同 publish/gate.py：date_issue / nav_rows）
xc = {}
if universe._has_table(conn, "nav_cross_check"):
    for r in conn.execute(
            "SELECT business_date, SUM(CASE WHEN date_class IN"
            " ('date_shift_confirmed','date_shift_suspected','stale','undetermined')"
            " THEN 1 ELSE 0 END) AS issue, COUNT(*) AS n,"
            " SUM(CASE WHEN date_class='missing' THEN 1 ELSE 0 END) AS missing"
            " FROM nav_cross_check GROUP BY business_date"):
        n = int(r["n"] or 0)
        issue = int(r["issue"] or 0)
        xc[str(r["business_date"])[:10]] = {
            "issue": issue, "nav_rows": n, "missing": int(r["missing"] or 0),
            "ratio": round(1.0 * issue / n, 6) if n else None}

# 当日实际运行/发布情况
runs = {}
for r in conn.execute("SELECT started_at, mode, status FROM run"
                     " WHERE started_at>=?", (dates[0] + "T00:00:00",)):
    day = str(r["started_at"])[:10]
    if str(r["mode"]) == "daily":
        runs.setdefault(day, []).append({"at": str(r["started_at"]), "status": str(r["status"])})

days = []
cross_checks = []
check_days = {dates[0], dates[len(dates) // 2], dates[-1]}

for day in dates:
    bd = _date.fromisoformat(day)
    pools = universe.build_pools(conn, cfg, day)
    rows = []
    for m in pools["members"]:
        code = str(m["fcode"])
        ds = hist.get(code, [])
        lo = bisect_left(ds, (_date.fromisoformat(day) - timedelta(days=180)).isoformat())
        hi = bisect_right(ds, day)
        rows.append(build_row(m, meta.get(code) or {}, ds[lo:hi], day,
                              ev_by_day.get(day)))
    x = xc.get(day) or {}
    out = summarize(rows, day, day, date_anomaly_pct=x.get("ratio"),
                    date_anomaly_num=x.get("issue"), date_anomaly_den=x.get("nav_rows"))
    rec = {
        "date": day, "weekday": bd.isoweekday(),
        "full_num": out["exact_date_coverage"]["num"],
        "full_den": out["full_universe_size"],
        "full_pct": out["exact_date_coverage"]["pct"],
        "due_num": out["verified_due_covered"],
        "due_den": out["due_universe_size"],
        "due_pct": round(100.0 * out["verified_due_covered"] / out["due_universe_size"], 2)
        if out["due_universe_size"] else None,
        "unknown_or_unverified_due": out["unknown_or_unverified_due"],
        "expected_num": out["expected_disclosure_coverage"]["num"],
        "expected_den": out["expected_disclosure_coverage"]["den"],
        "expected_pct": out["expected_disclosure_coverage"]["pct"],
        "usable_num": out["usable_nav_coverage"]["num"],
        "usable_pct": out["usable_nav_coverage"]["pct"],
        "overdue_num": out["overdue_disclosure_rate"]["num"],
        "overdue_den": out["overdue_disclosure_rate"]["den"],
        "overdue_pct": out["overdue_disclosure_rate"]["pct"],
        "unknown_schedule_count": out["unknown_schedule_count"],
        "no_series_count": out["params"]["no_series_count"],
        "date_anomaly_pct": x.get("ratio"),
        "legacy_90_pass": out["legacy_coverage_90"]["pass"],
        "legacy_90_pct": out["legacy_coverage_90"]["pct"],
        "due_pass": out["due_pass"], "full_pass": out["full_pass"],
        "qualified": out["qualified"], "blocked_by": out["blocked_by"],
        "published": runs.get(day, []),
        "published_ok": any(r["status"] == "success" for r in runs.get(day, [])),
        "by_class": {k: {kk: vv for kk, vv in v.items()} for k, v in out["by_class"].items()},
        "grace_excused": out["params"]["grace_excused"],
        "pool_reason": pools["by_reason"],
    }
    rec["diff_vs_legacy"] = (
        "both_pass" if rec["legacy_90_pass"] and rec["qualified"] else
        "new_only_admits" if rec["qualified"] else
        "legacy_only_admits" if rec["legacy_90_pass"] else "both_fail")
    days.append(rec)
    if day in check_days:
        try:
            nav = navcadence.evaluate(conn, cfg, day)
            cov = nav.get("coverage") or {}
            cross_checks.append({
                "date": day,
                "navcadence": {k: cov.get(k) for k in
                               ("exact_date", "expected_disclosure", "usable_nav",
                                "overdue_disclosure_rate", "unknown_schedule_count")},
                "policy": {"exact": out["exact_date_coverage"],
                           "expected": out["expected_disclosure_coverage"],
                           "usable": out["usable_nav_coverage"],
                           "overdue": out["overdue_disclosure_rate"],
                           "unknown": out["unknown_schedule_count"]},
                "match": {
                    "exact": (cov.get("exact_date") or {}).get("num") == out["exact_date_coverage"]["num"],
                    "expected": (cov.get("expected_disclosure") or {}).get("num")
                    == out["expected_disclosure_coverage"]["num"],
                    "usable": (cov.get("usable_nav") or {}).get("num") == out["usable_nav_coverage"]["num"],
                    "overdue": (cov.get("overdue_disclosure_rate") or {}).get("num")
                    == out["overdue_disclosure_rate"]["num"],
                    "unknown": cov.get("unknown_schedule_count") == out["unknown_schedule_count"],
                }})
        except Exception as exc:                          # noqa: BLE001
            cross_checks.append({"date": day, "error": "%s: %s" % (type(exc).__name__, exc)})
    log("%s 全量 %s/%s=%s%% 到期 %s/%s=%s%% qualified=%s"
        % (day, rec["full_num"], rec["full_den"], rec["full_pct"],
           rec["due_num"], rec["due_den"], rec["due_pct"], rec["qualified"]))

# 池口径差异：active 全量 vs 应披露池（12-09 的 8,754 vs 8,742）
pool_diff = {}
try:
    day = dates[-1]
    pools = universe.build_pools(conn, cfg, day)
    included = set(pools["included"])
    active = {str(r["fcode"]) for r in conn.execute(
        "SELECT fcode FROM fund WHERE COALESCE(fund_status,'active')='active'")}

    def detail(code):
        row = conn.execute(
            "SELECT fcode, name, fund_status, estab_date FROM fund WHERE fcode=?",
            (code,)).fetchone()
        agg = conn.execute("SELECT MIN(nav_date) a, MAX(nav_date) b FROM fund_nav_daily"
                           " WHERE fcode=? AND unit_nav IS NOT NULL", (code,)).fetchone()
        on = conn.execute("SELECT 1 FROM fund_nav_daily WHERE fcode=? AND nav_date=?"
                          " AND unit_nav IS NOT NULL LIMIT 1", (code, day)).fetchone()
        return {"fcode": code, "name": row["name"], "fund_status": row["fund_status"],
                "estab_date": row["estab_date"], "first_nav": agg["a"], "last_nav": agg["b"],
                "nav_on_date": 1 if on else 0}

    active_not_in = sorted(active - included)
    in_not_active = sorted(included - active)
    pool_diff = {
        "business_date": day,
        "active_n": len(active), "included_n": len(included),
        "diff_n": len(active) - len(included),
        "active_not_in_pool": [detail(c) for c in active_not_in],
        "in_pool_but_not_active": [detail(c) for c in in_not_active],
        "by_reason": pools["by_reason"],
        "should_disclose_size": pools["should_disclose_size"],
        "screening_size": pools["screening_size"],
        "unknown_lifecycle": pools["unknown_lifecycle"],
    }
except Exception as exc:                                  # noqa: BLE001
    pool_diff = {"error": "%s: %s" % (type(exc).__name__, exc)}

due_vals = sorted(d["due_pct"] for d in days if d["due_pct"] is not None)
full_vals = sorted(d["full_pct"] for d in days if d["full_pct"] is not None)


def _median(vals):
    if not vals:
        return None
    n = len(vals)
    return vals[n // 2] if n % 2 else round((vals[n // 2 - 1] + vals[n // 2]) / 2.0, 2)


payload = {
    "generated_at": _time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    "policy_version": POLICY_VERSION,
    "thresholds": {"due_min": DUE_MIN, "full_min": FULL_MIN,
                   "date_anomaly_max": DATE_ANOMALY_MAX, "legacy_min": LEGACY_MIN},
    "db": {"path": "/app/var/db/fundana.db", "mode": "readonly-uri"},
    "window": {"dates": dates, "n": len(dates)},
    "summary": {
        "days": len(days),
        "due_min": due_vals[0] if due_vals else None,
        "due_median": _median(due_vals),
        "due_max": due_vals[-1] if due_vals else None,
        "full_min": full_vals[0] if full_vals else None,
        "full_median": _median(full_vals),
        "full_max": full_vals[-1] if full_vals else None,
        "qualified_days": sum(1 for d in days if d["qualified"]),
        "legacy_90_pass_days": sum(1 for d in days if d["legacy_90_pass"]),
        "due_pass_days": sum(1 for d in days if d["due_pass"]),
        "full_pass_days": sum(1 for d in days if d["full_pass"]),
        "new_only_admits_days": sum(1 for d in days if d["diff_vs_legacy"] == "new_only_admits"),
        "both_fail_days": sum(1 for d in days if d["diff_vs_legacy"] == "both_fail"),
        "published_ok_days": sum(1 for d in days if d["published_ok"]),
    },
    "days": days,
    "cross_check": cross_checks,
    "pool_diff": pool_diff,
}
log("完成，用时 %.1fs" % (_time.time() - T0))
print("###JSON###")
print(_json.dumps(payload, ensure_ascii=False, indent=1, default=str))
