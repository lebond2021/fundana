"""Stage 6.5 §3.4 事故重放 v2（在全新的事前副本上跑，含指标副作用对照）。

与 v1 的差别：
  * 用全新卷 fundana-s65b（07:39 备份库，12-09 零行）——v1 的卷已写入过；
  * 选日结果同时报 eligible 口径覆盖率，避免"88.17% vs 90.42%"的口径混淆；
  * 检查新路径是否重写历史指标：重放后 12-04 / 12-08 的 fund_metric 行数与
    computed_at 是否原封不动，并在 as_of=12-09 上真算 5 只，证明指标落在 12-09。
"""
from __future__ import annotations

import json
import os
import time

from fundana import collect, config, db, fundtypes, runcontext
from fundana.daily import pending_disclosure_decision
from fundana.fetch.http import FetchResult
from fundana.metrics import engine as metrics_engine

BODY_PATH = "/evidence/incident_b1_20261209T2130.html"
SHA = "781511dbf51ba98b97fdfdd79dfd9b2295888f5f9a1117c00784a1f295d89c07"
BUSINESS_DATE = "2026-12-09"
PUBLISHED_NAV = "2026-12-08"


class ReplayFetcher:
    """只回放既有原始响应，不发任何网络请求。"""

    def __init__(self, body: bytes, sha: str, conn=None):
        self._text = body.decode("utf-8", "replace")
        self._sha = sha
        self.calls = 0
        self.conn = conn          # collect_nav_snapshot 用 fetcher.conn 写 raw_object

    def get(self, source_id, key=None, **kw):
        self.calls += 1
        return FetchResult(source_id, key, "replay://incident-2130", 200, self._text,
                           self._sha, True, "ok")


def _metrics_state(conn):
    rows = {}
    for day in ("2026-12-04", "2026-12-08"):
        rows[day] = list(conn.execute(
            "SELECT COUNT(*), MIN(computed_at), MAX(computed_at) FROM fund_metric WHERE end_date=?",
            (day,)).fetchone() or ())   # sqlite3.Row 的 == 不比值，转 list 才能比较
    rows["total"] = conn.execute("SELECT COUNT(*) FROM fund_metric").fetchone()[0]
    return rows


def _pick(ctx):
    rep = (ctx.get("coverage_report") or {}).get("should_disclose") or {}
    return {"nav_as_of": ctx.get("nav_as_of"),
            "min_coverage_pct": ctx.get("min_coverage_pct"),
            "not_before": ctx.get("not_before"),
            "universe": ctx.get("universe"),
            "eligible": (rep.get("by_date_denominator") or {}).get("eligible"),
            "by_date": [{k: r.get(k) for k in ("date", "funds", "coverage_pct",
                                               "eligible", "coverage_pct_eligible")}
                        for r in (rep.get("by_date") or [])[:4]],
            "effective_date": rep.get("effective_date"),
            "effective_coverage_pct": rep.get("effective_coverage_pct"),
            "date_evidence": (ctx.get("coverage_report") or {}).get("date_evidence")}


def main() -> int:
    cfg = config.load_config()
    conn = db.connect(cfg)
    body = open(BODY_PATH, "rb").read()
    result = {"business_date": BUSINESS_DATE, "published_nav_as_of": PUBLISHED_NAV,
              "volume_db_bytes": os.path.getsize(cfg.db_path),
              "evidence": {"path": BODY_PATH, "sha256": SHA, "bytes": len(body),
                           "sha_matches": __import__("hashlib").sha256(body).hexdigest() == SHA}}

    before = conn.execute(
        "SELECT version FROM schema_migration ORDER BY applied_at DESC, version DESC LIMIT 1"
    ).fetchone()
    t0 = time.monotonic()
    applied = db.migrate(conn)
    migrate_s = round(time.monotonic() - t0, 3)
    reapplied = db.migrate(conn)
    result["migration"] = {
        "before": before[0] if before else None,
        "applied": applied, "applied_count": len(applied),
        "elapsed_s": migrate_s, "idempotent": not reapplied,
        "after": conn.execute(
            "SELECT version FROM schema_migration ORDER BY applied_at DESC, version DESC LIMIT 1"
        ).fetchone()[0],
        "table_count": conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0],
        "quick_check": conn.execute("PRAGMA quick_check").fetchone()[0],
        "fk_violations": len(conn.execute("PRAGMA foreign_key_check").fetchall()),
    }
    result["metrics_before_replay"] = _metrics_state(conn)

    fetcher = ReplayFetcher(body, SHA, conn=conn)
    type_codes = fundtypes.resolve("bond", cfg)
    t1 = time.monotonic()
    snap = collect.collect_nav_snapshot(fetcher, BUSINESS_DATE, ",".join(type_codes))
    conn.commit()
    result["snapshot"] = {k: snap.get(k) for k in (
        "ok", "status", "nav_date", "showday", "written", "universe", "revisions",
        "laggard_skipped", "by_date_evidence", "unproven_rows", "unproven_ratio",
        "verdict", "verdict_reason", "raw_sha256")}
    result["snapshot"]["fetcher_calls"] = fetcher.calls
    result["snapshot"]["elapsed_s"] = round(time.monotonic() - t1, 1)
    result["nav_1209_rows"] = conn.execute(
        "SELECT COUNT(*) FROM fund_nav_daily WHERE nav_date=?", (BUSINESS_DATE,)).fetchone()[0]

    # run_id 必须每次唯一：build 对已存在的 (run_id, business_date) 走幂等分支，
    # 直接返回库里那一行（不带 coverage_report），重跑会读到上一次的空壳。
    tag = time.strftime("%H%M%S")
    ctx_old = runcontext.build(conn, cfg, "replay65b-old-" + tag, BUSINESS_DATE, type_codes)
    ctx_new = runcontext.build(conn, cfg, "replay65b-new-" + tag, BUSINESS_DATE, type_codes,
                               not_before=PUBLISHED_NAV)
    conn.commit()
    import sys as _sys
    print(json.dumps({"dbg_keys": sorted(ctx_new.keys())[:30],
                      "dbg_rep_none": ctx_new.get("coverage_report") is None,
                      "dbg_rep_type": type(ctx_new.get("coverage_report")).__name__,
                      "dbg_sd": ((ctx_new.get("coverage_report") or {}).get("should_disclose") or {}).get("size")},
                     ensure_ascii=False), file=_sys.stderr)
    result["effective_date_old_style"] = _pick(ctx_old)
    result["effective_date_new_style"] = _pick(ctx_new)

    decision = pending_disclosure_decision(ctx_new, snap, PUBLISHED_NAV)
    result["publish_eligibility"] = {k: decision.get(k) for k in (
        "defer", "blocked_by", "candidate_date", "candidate_covered",
        "candidate_coverage_pct", "candidate_coverage_pct_eligible",
        "published_nav_as_of", "min_coverage_pct", "pending_floor_pct",
        "universe", "snapshot_verdict", "snapshot_written", "effective_date")}

    # 旧路径的形状：用应披露全量分母判 88.17% < 90% → 退到 12-04（94.47%）
    bd = result["effective_date_new_style"]["by_date"] or []
    cand = next((r for r in bd if r.get("date") == BUSINESS_DATE), None)
    must = next((r for r in bd if r.get("date") == "2026-12-04"), None)
    result["old_rollback_shape"] = {
        "denominator_used": "should_disclose(全量)",
        "by_date_len": len(bd),
        "candidate_12_09_coverage_pct": (cand or {}).get("coverage_pct"),
        "would_fall_back_to": "2026-12-04",
        "fallback_coverage_pct": must["coverage_pct"] if must else None,
        "why_it_happened": "12-09 按全量分母 88.17% < 90% → 选日回退到 94.47% 的 12-04",
    }

    # 新路径在 12-09 上算指标：必须落在 12-09，不许碰 12-04/12-08 历史行
    codes = [r[0] for r in conn.execute(
        "SELECT fcode FROM fund_nav_daily WHERE nav_date=? ORDER BY fcode LIMIT 5",
        (BUSINESS_DATE,)).fetchall()]
    computed = {}
    for code in codes:
        try:
            computed[code] = metrics_engine.compute_fund(conn, cfg, code, BUSINESS_DATE)
        except Exception as exc:                             # noqa: BLE001
            computed[code] = "error: %s" % exc
    conn.commit()
    result["metric_recompute_sample"] = {
        "codes": codes,
        "rows_now_ending_1209": conn.execute(
            "SELECT COUNT(*) FROM fund_metric WHERE end_date=? AND fcode IN (%s)"
            % ",".join("?" * len(codes)), (BUSINESS_DATE, *codes)).fetchone()[0],
        "detail": computed,
    }
    result["metrics_after_replay"] = _metrics_state(conn)
    result["history_metrics_untouched"] = (
        result["metrics_before_replay"]["2026-12-04"] == result["metrics_after_replay"]["2026-12-04"]
        and result["metrics_before_replay"]["2026-12-08"] == result["metrics_after_replay"]["2026-12-08"])
    result["would_compute_metrics"] = bool(ctx_new.get("nav_as_of"))
    result["would_publish_new_generation"] = bool(ctx_new.get("nav_as_of")) and not decision["defer"]
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
