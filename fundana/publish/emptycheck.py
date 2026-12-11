"""空榜归因（P1-02）：把"榜单全空"拆成可区分的五类，而不是一律报 empty_boards。

为什么必须分开：2026-12-08 那轮 base_pass=0，表面看是"没有基金达标"，实际是
metric_lookahead 把 7,492 只全部拒掉——指标算到了 12-07，筛选却按 12-04 判，
属于上下文不一致，不是业务空榜。如果两者都只写一句 empty_boards，看门狗报警时
根本分不清该修数据还是该修代码。

分类（classify 的 class 字段）：

* ok                     有榜单，正常发布
* compute_failed         screen_run 状态不是 done/success，属于计算失败
* universe_collapsed     基金池为 0 或不足历史中位数的 50%，属于系统异常
* stale_as_of            nav_as_of 比 business_date 老超过 nav_age_limit_days，历史数据残留
* data_insufficient      覆盖率/指标覆盖不足，或拒绝原因以数据缺失为主
* context_inconsistent   拒绝原因以 metric_lookahead 为主（同轮 as_of 不一致）
* criteria_empty         base_pass>0 但 formal=0，或拒绝原因以业务规则为主 —— 正常业务空榜
* board_anomaly          formal>0 但榜单 0 只，属于榜单生成逻辑异常

只有 ok 允许发布；criteria_empty 是"合法空榜"，仍然拦发布（空报告没有意义），
但会标 legitimate_empty=True 供 /health/daily 与看门狗区分处理。
"""
from __future__ import annotations

import json
import statistics
from typing import Any

OK = "ok"
COMPUTE_FAILED = "compute_failed"
UNIVERSE_COLLAPSED = "universe_collapsed"
STALE_AS_OF = "stale_as_of"
DATA_INSUFFICIENT = "data_insufficient"
CONTEXT_INCONSISTENT = "context_inconsistent"
CRITERIA_EMPTY = "criteria_empty"
BOARD_ANOMALY = "board_anomaly"
# F-78：有榜单也不能发布，如果这一版宣称的净值日没有被同一天的覆盖证据证明。
COVERAGE_UNQUALIFIED = "coverage_unqualified"

# 允许发布 / 属于正常业务空榜
PUBLISHABLE = frozenset({OK})
LEGITIMATE_EMPTY = frozenset({CRITERIA_EMPTY})

# 拒绝原因归类：数据缺失 vs 上下文不一致。其余一律算业务规则。
DATA_REASONS = frozenset({
    "no_nav", "nav_stale", "nav_missing", "nav_insufficient", "nav_gap_too_large",
    "metric_sparse_nav", "metric_stale_nav", "metric_stale_gt_7d", "no_1y_metrics",
    "metric_zero_risk", "estab_date_missing", "sampling_cadence_gt_7d",
    "scale_missing", "share_scale_missing", "profile_missing", "coverage_missing",
})
CONTEXT_REASONS = frozenset({"metric_lookahead", "as_of_frozen_drift",
                             "freshness_blocked", "nav_as_of_mismatch"})

_DEFAULT_NAV_AGE_LIMIT = 10


def _cfg_nav_age_limit(cfg) -> int:
    try:
        return int((cfg.get("quality", default={}) or {}).get(
            "nav_age_limit_days", _DEFAULT_NAV_AGE_LIMIT))
    except Exception:                                          # noqa: BLE001
        return _DEFAULT_NAV_AGE_LIMIT


def _run_row(conn, run_id: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM screen_run WHERE run_id=?", (run_id,)).fetchone()
    return dict(row) if row else None


def _board_counts(conn, run_id: str) -> dict[str, int]:
    rows = conn.execute("SELECT board, COUNT(*) AS c FROM screen_pick"
                        " WHERE run_id=? GROUP BY board", (run_id,)).fetchall()
    return {(r["board"] if hasattr(r, "keys") else r[0]):
            (r["c"] if hasattr(r, "keys") else r[1]) for r in rows}


def _reason_histogram(conn, run_id: str) -> dict[str, int]:
    hist: dict[str, int] = {}
    for row in conn.execute("SELECT reason_codes_json FROM screen_decision"
                            " WHERE run_id=?", (run_id,)):
        raw = row["reason_codes_json"] if hasattr(row, "keys") else row[0]
        try:
            codes = json.loads(raw or "[]")
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(codes, list):
            continue
        for code in codes:
            if isinstance(code, str):
                hist[code] = hist.get(code, 0) + 1
    return hist


def _universe_baseline(conn, business_date: str, exclude_run: str) -> int | None:
    rows = conn.execute(
        "SELECT universe_count FROM screen_run WHERE run_id<>?"
        " AND business_date<? AND status IN ('success','done')"
        " AND universe_count>0 ORDER BY business_date DESC LIMIT 5",
        (exclude_run, business_date)).fetchall()
    vals = [(r["universe_count"] if hasattr(r, "keys") else r[0]) for r in rows]
    vals = [int(v) for v in vals if v]
    return int(statistics.median(vals)) if vals else None


def _share(hist: dict[str, int], codes: frozenset[str], total: int) -> float:
    if total <= 0:
        return 0.0
    return sum(n for c, n in hist.items() if c in codes) / float(total)


FORMAL_BOARDS = ("bond_stable", "bond_enhanced")


def _coverage_gate(conn, run: dict[str, Any]) -> dict[str, Any] | None:
    """F-78：用冻结覆盖证据复核这轮宣称的净值日。

    返回 None = 该库/该轮不适用（0064 之前的历史 run、没有 context_id 的老测试
    库），保持旧行为；返回 dict = 必须按证据判定。判定放在"有榜单就 ok"之前，
    否则非空榜单会盖掉覆盖不合格这件事——这正是 6.11 之前的状态。
    """
    ctx_id = str(run.get("context_id") or "")
    if not ctx_id:
        return None
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(run_context_v2)")}
    except Exception:                                          # noqa: BLE001
        return None
    if "coverage_evidence_json" not in cols:
        return None
    row = conn.execute("SELECT coverage_evidence_json FROM run_context_v2"
                       " WHERE context_id=?", (ctx_id,)).fetchone()
    if row is None or not row[0]:
        return {"ok": False, "codes": ["coverage_evidence_missing"],
                "detail": "上下文 %s 无冻结覆盖证据" % ctx_id}
    try:
        evidence = json.loads(row[0])
    except (TypeError, ValueError) as exc:
        return {"ok": False, "codes": ["coverage_evidence_corrupt"],
                "detail": "覆盖证据解析失败：%s" % exc}
    from .. import coverage_evidence as ce
    res = ce.verify(evidence, nav_as_of=(run.get("nav_as_of") or None),
                    business_date=(run.get("business_date") or None))
    if res.get("ok"):
        return res
    return {"ok": False, "codes": res.get("codes"),
            "detail": "%s（证据目标日 %s / 发布净值日 %s）"
                      % (res.get("detail") or "", res.get("target_nav_date"),
                         res.get("nav_as_of"))}


def classify(conn, run_id: str, cfg=None, *, formal_only: bool = False) -> dict[str, Any]:
    """对一次 screen_run 的空榜做归因。只读，可重复调用。

    formal_only=True 时只把正式榜（FORMAL_BOARDS）算作"有榜单"：观察榜、锁定榜、
    新锐榜这些非正式榜即使各有上百只，也不能证明本轮正式筛选算成功了。
    2026-12-08 的 S4/S5 就是被这个盲区放过的——base_pass=0、formal=0，但
    bond_watch 有 100 只 / bond_locked 结转 12 只，classify 直接返回 ok。
    """
    run = _run_row(conn, run_id)
    if run is None:
        return {"class": COMPUTE_FAILED, "publishable": False, "legitimate_empty": False,
                "detail": "screen_run_missing", "run_id": run_id, "counts": {},
                "dominant_reasons": [], "reason_total": 0}

    counts = _board_counts(conn, run_id)
    picks = sum(counts.values())
    formal_picks = sum(int(counts.get(b, 0) or 0) for b in FORMAL_BOARDS)
    non_formal = picks - formal_picks
    # 归因判据：默认看全部榜单（保持旧行为），formal_only 只看正式榜
    gate_picks = formal_picks if formal_only else picks
    status = (run.get("status") or "").lower()
    business_date = (run.get("business_date") or "")[:10]
    nav_as_of = (run.get("nav_as_of") or "")[:10]
    universe = int(run.get("universe_count") or 0)
    base_pass = int(run.get("base_pass_count") or 0)
    formal = int(run.get("formal_count") or 0)
    hist = _reason_histogram(conn, run_id)
    total = sum(hist.values())
    dominant = sorted(hist.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
    out: dict[str, Any] = {
        "run_id": run_id, "counts": counts, "picks": picks,
        "formal_picks": formal_picks, "non_formal_picks": non_formal,
        "formal_only": bool(formal_only),
        "business_date": business_date, "nav_as_of": nav_as_of,
        "universe": universe, "base_pass": base_pass, "formal": formal,
        "reason_total": total, "dominant_reasons": dominant,
        "legitimate_empty": False,
    }

    try:
        fresh = json.loads(run.get("freshness_json") or "{}")
    except (json.JSONDecodeError, TypeError):
        fresh = {}
    nav = (fresh.get("nav") or {}) if isinstance(fresh, dict) else {}
    metric = (fresh.get("metric") or {}) if isinstance(fresh, dict) else {}
    lookahead_rows = int(metric.get("lookahead_rows") or 0)

    def _done(cls: str, detail: str) -> dict[str, Any]:
        out["class"] = cls
        out["detail"] = detail
        out["publishable"] = cls in PUBLISHABLE
        out["legitimate_empty"] = cls in LEGITIMATE_EMPTY
        return out

    cov = _coverage_gate(conn, run)
    if cov is not None and not cov.get("ok"):
        return _done(COVERAGE_UNQUALIFIED, cov.get("detail") or "覆盖证据不足")
    if gate_picks > 0:
        if formal_only:
            return _done(OK, "正式榜非空：%d 只（全部榜单 %d 只）"
                         % (formal_picks, picks))
        return _done(OK, "榜单非空：%d 只" % picks)
    if status not in ("success", "done"):
        return _done(COMPUTE_FAILED, "screen_run status=%s" % (status or "?"))
    if universe <= 0:
        return _done(UNIVERSE_COLLAPSED, "基金池为 0")
    baseline = _universe_baseline(conn, business_date, run_id)
    if baseline and universe < baseline * 0.5:
        return _done(UNIVERSE_COLLAPSED,
                     "基金池 %d 只，不足历史中位数 %d 的 50%%" % (universe, baseline))
    if nav_as_of and business_date:
        try:
            from datetime import date
            age = (date.fromisoformat(business_date)
                   - date.fromisoformat(nav_as_of)).days
        except ValueError:
            age = None
        if age is not None and age > _cfg_nav_age_limit(cfg):
            return _done(STALE_AS_OF, "nav_as_of=%s 比 business_date=%s 老 %d 天"
                         % (nav_as_of, business_date, age))
    if str(nav.get("status") or "") == "blocked":
        return _done(DATA_INSUFFICIENT, "净值覆盖率不足：%s"
                     % (nav.get("effective_date") or "无有效净值日"))
    if lookahead_rows > 0 or _share(hist, CONTEXT_REASONS, total) >= 0.5:
        return _done(CONTEXT_INCONSISTENT,
                     "指标日期越过筛选日：lookahead_rows=%d，metric_lookahead 占 %d/%d"
                     % (lookahead_rows, hist.get("metric_lookahead", 0), total))
    if base_pass <= 0:
        if _share(hist, DATA_REASONS, total) >= 0.5:
            return _done(DATA_INSUFFICIENT,
                         "拒绝原因以数据缺失为主（%d/%d），主导：%s"
                         % (sum(n for c, n in hist.items() if c in DATA_REASONS),
                            total, ",".join(c for c, _ in dominant[:3])))
        return _done(CRITERIA_EMPTY,
                     "无基金通过准入（%d 只候选，主导原因：%s）"
                     % (universe, ",".join(c for c, _ in dominant[:3]) or "无"))
    if formal <= 0:
        return _done(CRITERIA_EMPTY,
                     "准入通过 %d 只，无一只进正式榜（非正式榜 %d 只不计入）"
                     % (base_pass, non_formal))
    return _done(BOARD_ANOMALY,
                 "formal=%d 但正式榜 0 只（非正式榜 %d 只）" % (formal, non_formal))
