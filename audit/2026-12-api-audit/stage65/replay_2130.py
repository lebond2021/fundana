"""Stage 6.5 §3.4 / §四 / §六：2026-12-09 21:30 真实事故重放。

证据来源（都是真实物，不是构造）：
  * 事故响应：raw_object 781511dbf51ba98b97fdfdd79dfd9b2295888f5f9a1117c00784a1f295d89c07
    （2026-12-09T21:30:13+08:00 抓取，4,769,290 字节，已导出到 stage65/evidence/）。
  * 事前库：07:39 的日常一致性备份 backups/20261209T073914-daily/fundana.db
    （generation 96，nav 最大 2026-12-08，12-09 零行）。
  * 事故现象：rc13 写入 12-09 净值 7,710 行、覆盖 88.19% < 90% → 回退 12-04
    （94.47%）→ 重算 25,179 条历史指标 → 生成错误的 screen_run 20261209T213912-screen-4f437f
    → publication_older_than_current 才拦住发布。

本脚本做三件事：
  1. 迁移 0050 → 0054（记录实际应用的迁移文件与耗时、幂等性）；
  2. 用事故响应跑 collect.collect_nav_snapshot，核对写入行数与行级日期证据；
  3. 分别用"旧口径"（无 not_before）与"新口径"（not_before=已发布 nav_as_of）构建
     运行上下文，并用 F-42 的 pending_disclosure_decision 判定发布资格。
"""
from __future__ import annotations

import json
import os
import time

from fundana import collect, config, db, fundtypes, runcontext, universe
from fundana.daily import pending_disclosure_decision
from fundana.fetch.http import FetchResult

BODY_PATH = "/evidence/incident_b1_20261209T2130.html"
SHA = "781511dbf51ba98b97fdfdd79dfd9b2295888f5f9a1117c00784a1f295d89c07"
BUSINESS_DATE = "2026-12-09"
PUBLISHED_NAV = "2026-12-08"


class ReplayFetcher:
    """只回放既有原始响应，不发任何网络请求。"""

    def __init__(self, conn, body: bytes, sha: str):
        self.conn = conn
        self._text = body.decode("utf-8", "replace")
        self._sha = sha
        self.calls = 0

    def get(self, source_id, key=None, **kw):
        self.calls += 1
        return FetchResult(source_id, key, "replay://incident-2130", 200, self._text,
                           self._sha, True, "ok")

    def mark_business_failure(self, res, status, msg):
        raise AssertionError("回放不应触发业务失败: %s/%s" % (status, msg))


def _counts(conn):
    out = {"fund": None, "fund_nav_daily": None, "fund_metric": None,
           "publication": None, "nav_max": None}
    for t in ("fund", "fund_nav_daily", "fund_metric", "publication"):
        out[t] = conn.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]
    out["nav_max"] = conn.execute("SELECT MAX(nav_date) FROM fund_nav_daily").fetchone()[0]
    out["generation"] = conn.execute("SELECT COALESCE(MAX(generation),0) FROM publication").fetchone()[0]
    return out


def main() -> int:
    cfg = config.load_config()
    conn = db.connect(cfg)
    body = open(BODY_PATH, "rb").read()
    result = {"business_date": BUSINESS_DATE, "published_nav_as_of": PUBLISHED_NAV,
              "evidence": {"body": BODY_PATH, "sha256": SHA, "bytes": len(body)}}

    # 1 迁移：0050 → 0054
    before_schema = conn.execute(
        "SELECT version FROM schema_migration ORDER BY applied_at DESC, version DESC LIMIT 1"
    ).fetchone()
    t0 = time.monotonic()
    applied = db.migrate(conn)
    migrate_s = round(time.monotonic() - t0, 3)
    t1 = time.monotonic()
    reapplied = db.migrate(conn)
    idempotent = not reapplied
    result["migration"] = {
        "before": before_schema[0] if before_schema else None,
        "applied": applied, "applied_count": len(applied),
        "elapsed_s": migrate_s, "idempotent": idempotent,
        "after": conn.execute(
            "SELECT version FROM schema_migration ORDER BY applied_at DESC, version DESC LIMIT 1"
        ).fetchone()[0],
        "table_count": conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0],
        "quick_check": conn.execute("PRAGMA quick_check").fetchone()[0],
        "fk_violations": len(conn.execute("PRAGMA foreign_key_check").fetchall()),
    }
    result["before_state"] = _counts(conn)

    # 2 事故响应重放
    fetcher = ReplayFetcher(conn, body, SHA)
    type_codes = fundtypes.resolve("bond", cfg)
    snap = collect.collect_nav_snapshot(fetcher, BUSINESS_DATE, ",".join(type_codes))
    conn.commit()
    result["snapshot"] = {k: snap.get(k) for k in (
        "ok", "status", "nav_date", "showday", "written", "universe", "revisions",
        "laggard_skipped", "by_date_evidence", "unproven_rows", "unproven_ratio",
        "verdict", "verdict_reason", "previous_date", "previous_written",
        "snapshot_rows", "raw_sha256")}
    result["snapshot"]["fetcher_calls"] = fetcher.calls
    result["after_snapshot_state"] = _counts(conn)
    result["nav_1209_rows"] = conn.execute(
        "SELECT COUNT(*) FROM fund_nav_daily WHERE nav_date=?", (BUSINESS_DATE,)).fetchone()[0]

    # 3 旧口径 vs 新口径选日
    ctx_old = runcontext.build(conn, cfg, "replay65-old", BUSINESS_DATE, type_codes)
    ctx_new = runcontext.build(conn, cfg, "replay65-new", BUSINESS_DATE, type_codes,
                              not_before=PUBLISHED_NAV)
    conn.commit()

    def _pick(ctx):
        rep = (ctx.get("coverage_report") or {}).get("should_disclose") or {}
        return {"nav_as_of": ctx.get("nav_as_of"), "min_coverage_pct": ctx.get("min_coverage_pct"),
                "not_before": ctx.get("not_before"), "universe": ctx.get("universe"),
                "by_date": (rep.get("by_date") or [])[:4],
                "date_evidence": (ctx.get("coverage_report") or {}).get("date_evidence")}
    result["effective_date_old"] = _pick(ctx_old)
    result["effective_date_new"] = _pick(ctx_new)

    decision = pending_disclosure_decision(ctx_new, snap, PUBLISHED_NAV)
    result["publish_eligibility"] = {k: decision[k] for k in (
        "defer", "blocked_by", "candidate_date", "candidate_covered",
        "candidate_coverage_pct", "published_nav_as_of", "min_coverage_pct",
        "pending_floor_pct", "universe", "snapshot_verdict", "snapshot_written")}

    # 4 事故轮是否会产生新的正式筛选（新路径应当不做）
    result["would_compute_metrics"] = bool(ctx_new.get("nav_as_of"))
    result["would_publish_new_generation"] = bool(ctx_new.get("nav_as_of")) and not decision["defer"]
    result["after_state"] = _counts(conn)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
