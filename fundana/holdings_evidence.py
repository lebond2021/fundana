"""F-110：债券持仓披露口径证据（complete / top5_partial）与「缺失不等于 0」。

季报只披露**前五名**债券投资明细；半年报/年报披露**全部**债券明细。旧风险门把
"披露集合" 当完整组合用 —— 某类别没出现就被算成 0。2026Q3 的 F-72 跨期污染清理
把 016662 的转债行删掉后，PURE_CONVERTIBLE_BLOCK(5.0) 直接从 block 变 pass，
这是"缺失当 0"造成的假通过（Stage 6.17 P0）。

本模块只做证据判定，不改数据：
* scope = complete        —— 披露合计对得上债券占净比（≥85%），或行数>5 且合计≥90
* scope = top5_partial    —— 只有部分披露（季报前五大），合计远低于债券占净比
* scope = suspect_sum     —— 合计>110%，跨期混写/重复，不能当披露口径用
* scope = unknown_scope   —— 没有资产配置可对照，无法判定覆盖比例
类别权重的取值规则：
  1) 最新一期是 complete → 用该期值（完整披露可直接证伪"没有该类别"）；
  2) 最新一期不是 complete → 用窗口内**实际观测到**的最大该类权重（观测到的是
     下界，可信；从未观测到不是 0，是未知）；
  3) 最新一期是 suspect_sum → 退回到最近一个非 suspect 期取数。
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any, Callable

from .disclosure import disclosure_lag_days, period_end

SCOPE_COMPLETE = "complete"
SCOPE_PARTIAL = "top5_partial"
SCOPE_SUSPECT = "suspect_sum"
SCOPE_UNKNOWN = "unknown_scope"

COMPLETE_RATIO = 0.85      # 合计/债券占净比 ≥ 85% 视为完整披露
SUSPECT_SUM = 110.0        # 合计 > 110% 视为跨期混写/重复
DEFAULT_MAX_AGE_DAYS = 270
DEFAULT_LOOKBACK = 4       # 最近 4 个报告期（一年）

CLASSES = ("convertible", "rate", "credit", "other")

KindFn = Callable[[str, Any], str]


def classify_scope(n_holdings: int, sum_pct: float | None,
                   bond_alloc_pct: float | None = None) -> tuple[str, str]:
    """返回 (scope, basis)。只按可核对的数字判定，不猜数据来源。"""
    if not n_holdings or sum_pct is None:
        return SCOPE_UNKNOWN, "no_rows"
    if sum_pct > SUSPECT_SUM:
        return SCOPE_SUSPECT, "sum=%.2f>110" % sum_pct
    if bond_alloc_pct and bond_alloc_pct > 0:
        ratio = sum_pct / bond_alloc_pct
        if ratio >= COMPLETE_RATIO:
            return SCOPE_COMPLETE, "sum/alloc=%.3f" % ratio
        return SCOPE_PARTIAL, "sum/alloc=%.3f" % ratio
    if n_holdings > 5 and sum_pct >= 90.0:
        return SCOPE_COMPLETE, "rows=%d,sum=%.2f" % (n_holdings, sum_pct)
    return SCOPE_UNKNOWN, "no_alloc,rows=%d" % n_holdings


def _period_aggregates(conn, fcode: str) -> dict[str, dict[str, Any]]:
    rows = conn.execute(
        "SELECT report_period, COUNT(*) AS n, SUM(pct_nav) AS s"
        " FROM fund_holding_bond WHERE fcode=? GROUP BY report_period",
        (fcode,)).fetchall()
    return {str(r[0]): {"n": int(r[1] or 0),
                        "sum": None if r[2] is None else float(r[2])} for r in rows}


def _usable_periods(conn, fcode: str, as_of: str, *, max_age_days: int) -> list[dict[str, Any]]:
    """按报告期倒序返回 as_of 时点已经披露、且未超龄的报告期。"""
    try:
        day = date.fromisoformat(str(as_of)[:10])
    except ValueError:
        return []
    out: list[dict[str, Any]] = []
    for period, agg in _period_aggregates(conn, fcode).items():
        end = period_end(period)
        if end is None:
            continue
        if end + timedelta(days=disclosure_lag_days(period)) > day:
            continue          # 还没到法定披露日，不能用（P1-5 防前视）
        age = (day - end).days
        if age > max_age_days:
            continue
        out.append({"report_period": period, "period_end": end.isoformat(),
                    "age_days": age, "n_holdings": agg["n"], "sum_pct": agg["sum"]})
    out.sort(key=lambda x: x["period_end"], reverse=True)
    return out


def _period_rows(conn, fcode: str, period: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT bond_name, bond_class, pct_nav FROM fund_holding_bond"
        " WHERE fcode=? AND report_period=? AND pct_nav IS NOT NULL",
        (fcode, period)).fetchall()
    return [{"name": r[0] or "", "stored": r[1], "pct": float(r[2])} for r in rows]


def _class_sums(rows: list[dict[str, Any]], kind: KindFn) -> dict[str, float]:
    out = dict.fromkeys(CLASSES, 0.0)
    for r in rows:
        k = kind(r["name"], r["stored"])
        out[k] = out.get(k, 0.0) + r["pct"]
    return {k: round(v, 4) for k, v in out.items()}


def _resolve_classes(conn, fcode: str, usable: list[dict[str, Any]],
                     kind: KindFn) -> dict[str, dict[str, Any]]:
    """类别权重的取数规则（F-110 的核心口径）。

    * 完整披露期给出**精确**值（包括 0 —— 完整披露里没有该类别，就是真的没有）；
    * 部分披露期只能给出**下界**：非零观测计入，缺行不计入（不把缺失当 0）；
    * 完整披露比它更早的部分披露更具说服力，因此只采信「不早于最新完整披露期」
      的部分观测；没有完整披露期时，采信窗口内所有部分观测的最大值。
    返回 {class: {pct, basis: complete|observed|unproven, period}}。
    """
    complete = [p for p in usable if p["scope"] == SCOPE_COMPLETE]
    newest_complete = complete[0] if complete else None
    out: dict[str, dict[str, Any]] = {}
    for cls in CLASSES:
        exact: tuple[float, str] | None = None
        if newest_complete is not None:
            val = _class_sums(_period_rows(conn, fcode, newest_complete["report_period"]),
                              kind)[cls]
            exact = (round(val, 4), newest_complete["report_period"])
        observed: tuple[float, str] | None = None
        for p in usable:
            if p["scope"] == SCOPE_COMPLETE:
                continue
            if newest_complete is not None and p["period_end"] < newest_complete["period_end"]:
                continue
            val = _class_sums(_period_rows(conn, fcode, p["report_period"]), kind)[cls]
            if val > 0 and (observed is None or val > observed[0]):
                observed = (round(val, 4), p["report_period"])
        if exact is not None and (observed is None or exact[0] >= observed[0]):
            out[cls] = {"pct": exact[0], "basis": "complete", "period": exact[1]}
        elif observed is not None:
            out[cls] = {"pct": observed[0], "basis": "observed", "period": observed[1]}
        elif exact is not None:
            out[cls] = {"pct": exact[0], "basis": "complete", "period": exact[1]}
        else:
            out[cls] = {"pct": 0.0, "basis": "unproven", "period": None}
    return out



def evidence(conn, fcode: str, as_of: str, *, kind: KindFn | None = None,
             bond_alloc_pct: float | None = None,
             max_age_days: int = DEFAULT_MAX_AGE_DAYS,
             lookback: int = DEFAULT_LOOKBACK) -> dict[str, Any]:
    """某只基金在 as_of 时点的持仓证据：口径、下界、是否可证伪"没有该类别"。"""
    kind = kind or (lambda name, stored: stored or "other")
    periods = _usable_periods(conn, fcode, as_of, max_age_days=max_age_days)
    if not periods:
        return {"available": False, "reason": "no_holdings", "periods": [],
                "report_period": None, "scope": None, "classes": {},
                "certified_absence": False, "scope_limited": True}
    for p in periods[:lookback]:
        scope, basis = classify_scope(p["n_holdings"], p["sum_pct"], bond_alloc_pct)
        p["scope"], p["basis"] = scope, basis
    usable = [p for p in periods[:lookback] if p["scope"] != SCOPE_SUSPECT]
    if not usable:
        top = periods[0]
        return {"available": False, "reason": "suspect_holdings", "periods": periods[:lookback],
                "report_period": top["report_period"], "scope": top["scope"], "classes": {},
                "certified_absence": False, "scope_limited": True,
                "n_holdings": top["n_holdings"], "sum_pct": top["sum_pct"]}
    current = usable[0]
    rows = _period_rows(conn, fcode, current["report_period"])
    pcts = sorted((r["pct"] for r in rows), reverse=True)
    latest_complete = current["scope"] == SCOPE_COMPLETE
    classes = _resolve_classes(conn, fcode, usable, kind)
    suspect = [p for p in periods[:lookback] if p["scope"] == SCOPE_SUSPECT]

    return {
        "available": True,
        "report_period": current["report_period"],
        "period_end": current["period_end"],
        "age_days": current["age_days"],
        "scope": current["scope"],
        "scope_basis": current["basis"],
        "n_holdings": current["n_holdings"],
        "sum_pct": None if current["sum_pct"] is None else round(current["sum_pct"], 2),
        "bond_alloc_pct": bond_alloc_pct,
        "top1_pct": round(pcts[0], 2) if pcts else None,
        "top10_pct": round(sum(pcts[:10]), 2) if pcts else None,
        "classes": classes,
        "certified_absence": bool(latest_complete),
        "scope_limited": not latest_complete,
        # 最新一期原始口径与被跳过的期：当期是 suspect_sum 时取数期会后退，
        # 这两个字段让调用方仍能看见"最新一期不可用"。
        "latest_period": periods[0]["report_period"],
        "latest_scope": periods[0]["scope"],
        "suspect_periods": [{"report_period": p["report_period"], "sum_pct": p["sum_pct"]}
                            for p in suspect],
        "periods": [{"report_period": p["report_period"], "scope": p.get("scope"),
                     "n_holdings": p["n_holdings"],
                     "sum_pct": None if p["sum_pct"] is None else round(p["sum_pct"], 2),
                     "age_days": p["age_days"]} for p in periods[:lookback]],
    }


def record_disclosure(conn, fcode: str, report_period: str, *, scope: str,
                      n_holdings: int | None, sum_pct: float | None,
                      bond_alloc_pct: float | None = None,
                      observed_at: str | None = None, raw_sha256: str | None = None,
                      basis: str | None = None, now: str | None = None,
                      revision_reason: str | None = None) -> dict[str, Any]:
    """把某期披露口径写入台账；同一期内容变化时追加版本行，不删历史。"""
    now = now or date.today().isoformat() + "T00:00:00+08:00"
    prev = conn.execute(
        "SELECT scope, n_holdings, sum_pct, observed_at, raw_sha256, first_seen_at"
        " FROM fund_holding_disclosure WHERE fcode=? AND report_period=?",
        (fcode, report_period)).fetchone()
    prev_json = None
    if prev is not None:
        prev_json = json.dumps({"scope": prev[0], "n_holdings": prev[1],
                                "sum_pct": prev[2], "observed_at": prev[3],
                                "raw_sha256": prev[4]}, ensure_ascii=False)
    same = (prev is not None
            and prev[0] == scope and prev[1] == n_holdings
            and _same_num(prev[2], sum_pct) and prev[4] == raw_sha256)
    if same:
        return {"written": False, "reason": "unchanged", "revision": None}
    first_seen = prev[5] if prev is not None and prev[5] else now
    if prev is None:
        reason = revision_reason or "first_record"
    elif revision_reason:
        reason = revision_reason
    elif prev[1] != n_holdings:
        reason = "same_period_rewrite"
    else:
        reason = "same_period_rewrite"
    conn.execute(
        "INSERT INTO fund_holding_disclosure(fcode, report_period, scope, n_holdings, sum_pct,"
        " bond_alloc_pct, observed_at, first_seen_at, raw_sha256, basis, determined_at)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?)"
        " ON CONFLICT(fcode, report_period) DO UPDATE SET scope=excluded.scope,"
        " n_holdings=excluded.n_holdings, sum_pct=excluded.sum_pct,"
        " bond_alloc_pct=excluded.bond_alloc_pct, observed_at=excluded.observed_at,"
        " raw_sha256=excluded.raw_sha256, basis=excluded.basis,"
        " determined_at=excluded.determined_at",
        (fcode, report_period, scope, n_holdings, sum_pct, bond_alloc_pct, observed_at,
         first_seen, raw_sha256, basis, now))
    conn.execute(
        "INSERT INTO fund_holding_disclosure_version(fcode, report_period, scope, n_holdings,"
        " sum_pct, bond_alloc_pct, observed_at, raw_sha256, revision_reason, prev_json,"
        " recorded_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (fcode, report_period, scope, n_holdings, sum_pct, bond_alloc_pct, observed_at,
         raw_sha256, reason, prev_json, now))
    return {"written": True, "reason": reason, "revision": prev_json is not None}


def _same_num(a, b) -> bool:
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    return abs(float(a) - float(b)) < 1e-6
