"""Stage 6.5 §10.1：DJ-03 作为首个完整融合案例（隔离库，不碰生产）。

闭环顺序：真实请求 → 原始响应/sha → 解析 → 份额身份 → 写入隔离 canonical →
重算指标 → 溯源与日期门禁可读 → 撤源（F-44 指标失效）→ 再启用（幂等）。

关键验收：
  * 不手工补 raw_object 来骗过 provenance_integrity；
  * value 与 nav 相等时不编累计净值（acc_nav 置空）；
  * 撤源后该基金不得继续用旧指标参与筛选。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from fundana import config, db, navfusion
from fundana.data_health import provenance_audit
from fundana.fetch.http import Fetcher
from fundana.metrics import consistency as metrics_consistency
from fundana.metrics import engine as metrics_engine

CODE = "213907"
AS_OF = "2026-12-08"


def _nav_rows(conn, source=None):
    q = "SELECT COUNT(*), MIN(nav_date), MAX(nav_date) FROM fund_nav_daily WHERE fcode=?"
    args = [CODE]
    if source:
        q += " AND nav_source=?"
        args.append(source)
    row = conn.execute(q, args).fetchone()
    return {"rows": row[0], "first": row[1], "last": row[2]}


def _metric_rows(conn):
    return conn.execute(
        "SELECT COUNT(*), MIN(end_date), MAX(end_date) FROM fund_metric WHERE fcode=?",
        (CODE,)).fetchone()[:]


def _invalid_rows(conn):
    try:
        return conn.execute("SELECT COUNT(*) FROM fund_metric_invalid WHERE fcode=?",
                            (CODE,)).fetchone()[0]
    except Exception:                                        # noqa: BLE001
        return None


def _prov(conn, cfg, nav_as_of):
    try:
        rep = provenance_audit(conn, nav_since=nav_as_of,
                              allowed_sources=set(cfg.sources or {}))
    except Exception as exc:                                 # noqa: BLE001
        return {"error": "%s: %s" % (type(exc).__name__, exc)}
    return {"status": rep.get("status"), "ok": rep.get("ok"),
            "missing_total": rep.get("missing_total"),
            "bad_format_total": rep.get("bad_format_total"),
            "unregistered_sources": rep.get("unregistered_sources"),
            "tables": [(t.get("table"), t.get("ok"), t.get("missing")) for t in (rep.get("tables") or [])]}


def _sha_check(conn, cfg, source):
    rows = conn.execute(
        "SELECT nav_date, raw_sha256 FROM fund_nav_daily WHERE fcode=? AND nav_source=?",
        (CODE, source)).fetchall()
    db_ok = 0
    db_missing = []
    for nav_date, sha in rows:
        hit = conn.execute("SELECT 1 FROM raw_object WHERE sha256=?", (sha,)).fetchone()
        if hit:
            db_ok += 1
        else:
            db_missing.append(sha)
    raw_root = Path(cfg.paths.raw if hasattr(cfg, "paths") else "var/raw")
    files = 0
    for nav_date, sha in rows:
        if sha and (raw_root / sha[:2] / sha).exists():
            files += 1
    code_rows = conn.execute(
        "SELECT COUNT(*) FROM fund_nav_daily WHERE fcode=?", (CODE,)).fetchone()[0]
    code_missing = conn.execute(
        "SELECT COUNT(*) FROM fund_nav_daily WHERE fcode=? AND NOT EXISTS"
        " (SELECT 1 FROM raw_object o WHERE o.sha256=fund_nav_daily.raw_sha256)",
        (CODE,)).fetchone()[0]
    return {"rows": len(rows), "raw_object_ok": db_ok,
            "code_rows": code_rows, "code_missing_raw": code_missing,
            "raw_object_missing": len(db_missing), "missing_samples": db_missing[:5],
            "raw_files_on_disk": files, "raw_root": str(raw_root)}


def main() -> int:
    cfg = config.load_config()
    conn = db.connect(cfg)
    run_id = db.start_run(conn, "fusion65", cfg.config_hash, cfg.code_version,
                          notes="dj03 closed loop")
    out = {"code": CODE, "as_of": AS_OF, "run_id": run_id}
    out["pre"] = {"nav_all": _nav_rows(conn), "nav_dj": _nav_rows(conn, "dj_nav"),
                  "metric": _metric_rows(conn), "invalid": _invalid_rows(conn),
                  "prov": _prov(conn, cfg, AS_OF)}
    probe = conn.execute(
        "SELECT 1 FROM fund_nav_daily WHERE fcode=? AND nav_date=?", (CODE, AS_OF)).fetchone()
    out["pre"]["has_target_date"] = probe is not None
    # 首跑之前可能已有上一次试跑的 dj_nav 行（本脚本曾在 retract 步骤失败）。
    # 用公开的撤源操作把它复位成"融合前"状态，而不是手工 DELETE。
    if out["pre"]["nav_dj"]["rows"]:
        out["reset"] = navfusion.retract_source(conn, cfg, source="dj_nav",
                                               reason="stage65_reset_before_run", as_of=AS_OF)
        out["pre_after_reset"] = {"nav_dj": _nav_rows(conn, "dj_nav"),
                                 "metric": _metric_rows(conn),
                                 "invalid": _invalid_rows(conn)}

    fetcher = Fetcher(cfg, conn, run_id)
    out["fuse_live"] = navfusion.fuse(conn, cfg, fetcher, [CODE], as_of=AS_OF,
                                     source="dj_nav", note="stage65 dj03 live")
    out["post_fuse"] = {"nav_dj": _nav_rows(conn, "dj_nav"),
                        "sha": _sha_check(conn, cfg, "dj_nav")}
    sample = conn.execute(
        "SELECT nav_date, unit_nav, acc_nav, growth_pct, date_evidence, raw_sha256"
        " FROM fund_nav_daily WHERE fcode=? AND nav_source=? ORDER BY nav_date LIMIT 3",
        (CODE, "dj_nav")).fetchall()
    out["post_fuse"]["sample_rows"] = [list(r) for r in sample]

    # 指标：逐只重算（as_of=目标净值日），看指标是否真能落在 12-08
    try:
        out["metric_recompute"] = metrics_engine.compute_fund(conn, cfg, CODE, AS_OF)
    except Exception as exc:                                 # noqa: BLE001
        out["metric_recompute"] = {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}
    conn.commit()
    out["post_metric"] = {"metric": _metric_rows(conn)}
    out["prov_after_fuse"] = _prov(conn, cfg, AS_OF)

    # 撤源：整行归档 + 指标失效重算（F-44）
    out["retract"] = navfusion.retract_source(conn, cfg, source="dj_nav",
                                             reason="stage65_disabled", as_of=AS_OF)
    out["post_retract"] = {"nav_dj": _nav_rows(conn, "dj_nav"),
                           "metric": _metric_rows(conn),
                           "invalid": _invalid_rows(conn),
                           "retracted": conn.execute(
                               "SELECT COUNT(*) FROM fund_nav_retracted WHERE fcode=?",
                               (CODE,)).fetchone()[0],
                           "prov": _prov(conn, cfg, AS_OF)}

    # 再启用：必须能重新融合，并且第二次幂等
    out["fuse_reenable"] = navfusion.fuse(conn, cfg, fetcher, [CODE], as_of=AS_OF,
                                          source="dj_nav", note="stage65 dj03 re-enabled")
    out["fuse_reenable_again"] = navfusion.fuse(conn, cfg, fetcher, [CODE], as_of=AS_OF,
                                               source="dj_nav", note="stage65 dj03 idempotent")
    try:
        out["metric_recompute_after_reenable"] = metrics_engine.compute_fund(conn, cfg, CODE, AS_OF)
    except Exception as exc:                                 # noqa: BLE001
        out["metric_recompute_after_reenable"] = {"ok": False,
                                                  "error": "%s: %s" % (type(exc).__name__, exc)}
    conn.commit()
    out["final"] = {"nav_dj": _nav_rows(conn, "dj_nav"), "metric": _metric_rows(conn),
                    "events": navfusion.events(conn, limit=6)}
    # 部分撤源：撤掉 2024 年的行，剩余数据必须能重算出新指标（不是整只清空）
    out["partial_retract"] = navfusion.retract_source(
        conn, cfg, source="dj_nav", reason="stage65_partial", as_of="2024-12-31")
    out["post_partial"] = {"nav_dj": _nav_rows(conn, "dj_nav"),
                           "metric": _metric_rows(conn),
                           "invalid": _invalid_rows(conn)}
    out["restore_all"] = navfusion.fuse(conn, cfg, fetcher, [CODE], as_of=AS_OF,
                                        source="dj_nav", note="stage65 restore after partial")
    try:
        out["metric_after_partial_restore"] = metrics_engine.compute_fund(conn, cfg, CODE, AS_OF)
    except Exception as exc:                                 # noqa: BLE001
        out["metric_after_partial_restore"] = {"ok": False,
                                              "error": "%s: %s" % (type(exc).__name__, exc)}
    conn.commit()

    # 白名单：未验证来源不得写正式净值
    try:
        navfusion.fuse(conn, cfg, fetcher, [CODE], as_of=AS_OF, source="em_lsjz", dry_run=True)
        out["refuse_unverified_source"] = {"rejected": False}
    except ValueError as exc:
        out["refuse_unverified_source"] = {"rejected": True, "error": str(exc)[:120]}

    out["final2"] = {"nav_dj": _nav_rows(conn, "dj_nav"), "metric": _metric_rows(conn),
                     "invalid": _invalid_rows(conn), "retracted_total": conn.execute(
                         "SELECT COUNT(*) FROM fund_nav_retracted WHERE fcode=?",
                         (CODE,)).fetchone()[0]}
    db.finish_run(conn, run_id, "success", notes="dj03 closed loop done")
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
