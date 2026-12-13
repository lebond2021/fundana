"""指标引擎：读 L2 净值 → 逐周期计算 → 写 fund_metric。"""
from __future__ import annotations

import json
from datetime import date
from typing import Any, Iterable

from .. import db
from . import contract, risk, window as window_mod

# P1-7：日快照只落打分/门禁真正用到的三个周期（1y/3y 是评分主干，3m 看短期拐点）。
# 全周期落盘会把体积放大到 3 倍而边际信息很低。
# F-57（Stage 6.8）：日快照必须覆盖打分用到的全部周期。旧实现只写 90/365/1095，
# 而正式榜要 30(1m)/180(6m)/730(2y)/1825(5y) —— 长期核心榜因 has_5y_annual 恒 False
# 连续多轮产出 0 只，被误读成"没有符合条件的基金"。周期扩容后每只基金 7 行/日，
# 体积约为原来的 2.3 倍（仍远小于净值表）。
DAILY_PERIODS = (30, 90, 180, 365, 730, 1095, 1825)


def _has_columns(conn, table: str, names: tuple[str, ...]) -> bool:
    """表存在且目标列齐全（迁移未跑/测试桩自建 schema 时返回 False）。"""
    try:
        rows = conn.execute("PRAGMA table_info(%s)" % table).fetchall()
    except Exception:  # noqa: BLE001
        return False
    have = {r[1] for r in rows}
    return bool(have) and all(n in have for n in names)


def _has_table(conn, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
    return row is not None


UNPROVEN_EVIDENCE = ("flat_unproven", "unproven_no_reference")


def _has_evidence_col(conn) -> bool:
    try:
        return any(r[1] == "date_evidence"
                   for r in conn.execute("PRAGMA table_info(fund_nav_daily)"))
    except Exception:
        return False


def load_series(conn, fcode: str, as_of: str) -> list[window_mod.NavRow]:
    # P0-2：证据不足的最新一日不能当指标终点（那会把"未披露的平盘猜测"
    # 变成真实收益序列的最后一天）。历史行保持原样：它们已经发布过，剔除
    # 会改写历史指标，等于用今天的证据标准重写过去。
    sql = ("SELECT nav_date, unit_nav, acc_nav, growth_pct FROM fund_nav_daily"
           " WHERE fcode=? AND nav_date<=?")
    params = [fcode, as_of]
    if _has_evidence_col(conn):
        # 未证实行在"任何日期"都不能进入指标：日期一变旧就自动变成可信历史，
        # 等于让"没披露、靠上一日平盘推出来的行"冒充正式净值，直接污染长周期
        # 收益/回撤/风险指标。这里只排除带明确未证实标记的行；
        # NULL（0053 之前的写入）视为"历史遗留、无标记"，照常保留——
        # 一是不能用今天的证据标准重写过去，二是 SQL 三值逻辑下
        # NOT (x AND NULL) 仍是 NULL，会把整段历史滤空。
        sql += (" AND COALESCE(date_evidence,'') NOT IN"
                " ('flat_unproven','unproven_no_reference')")
    rows = conn.execute(sql + " ORDER BY nav_date", params).fetchall()
    return [window_mod.NavRow(r["nav_date"], r["unit_nav"], r["acc_nav"], r["growth_pct"]) for r in rows]


def nav_signature(rows: Iterable[window_mod.NavRow]) -> str:
    import hashlib
    h = hashlib.sha256()
    for r in rows:
        h.update(f"{r.nav_date}|{r.unit_nav}|{r.growth_pct};".encode())
    return h.hexdigest()[:32]


# F-66：回撤只可能在"已观测点"上算出来。日频基金相邻观测间隔的常态上限由交易所
# 休市决定：周末 3 天、春节/国庆连休可达 10~11 天，因此"漏观测"的门槛必须高于长假，
# 取 15 天（>最大合法休市跨度）。低于该值的间隔属于正常日历，不构成证据缺陷。
# 平均间隔 >2.5 天只说明披露节奏比日频粗（周频约 7 天），单列为 low_freq 信息，
# 不把合法周频当成"跨缺口回撤"。
GAP_OBSERVED_ONLY_DAYS = 15
FREQ_OBSERVED_ONLY_DAYS = 2.5


def _risk_evidence(win, metrics: dict[str, Any], unusable: bool) -> dict[str, Any]:
    """给出"风险指标可估计到什么程度"的证据字段（F-66）。"""
    max_gap = win.max_gap_days
    freq = win.obs_freq_days
    base = {"max_gap_days": float(max_gap), "obs_freq_days": freq}
    if unusable:
        return {**base, "mdd_observed_only": None, "risk_estimable": 0,
                "risk_estimable_reason": "insufficient_observations"}
    parts = []
    if win.dropped_obs:
        parts.append("dropped_obs_%d" % int(win.dropped_obs))
    if max_gap > GAP_OBSERVED_ONLY_DAYS:
        parts.append("max_gap_%dd" % int(max_gap))
    info = []
    if (freq or 0) > FREQ_OBSERVED_ONLY_DAYS:
        info.append("low_freq_%.1fd" % float(freq))
    reason = "+".join(parts + info) if (parts or info) else None
    return {**base, "mdd_observed_only": 1 if parts else 0, "risk_estimable": 1,
            "risk_estimable_reason": reason}


def compute_fund(conn, cfg, fcode: str, as_of: str, *, only_missing: bool = False,
                 dry_run: bool = False) -> dict[str, Any]:
    series = load_series(conn, fcode, as_of)
    if not series:
        return {"fcode": fcode, "ok": False, "reason": "no_nav", "periods": 0, "dry": {}}
    sig = nav_signature(series)
    # F-94（Stage 6.17）：真实公司行为事件进收益链。事件表为空/缺表时返回 {}，
    # 调用方自然退回启发式路径，不因缺证据把整轮指标算崩。
    events: dict[str, tuple[float, float]] = {}
    event_meta: dict[str, int] = {}
    if not dry_run or True:
        try:
            from . import totalreturn as _tr
            events = _tr.load_events(conn, fcode, series[0].nav_date, as_of,
                                     meta=event_meta)
        except Exception:                                        # noqa: BLE001
            events = {}
    rf = float(cfg.get("risk", "risk_free_rate", default=0.0164))
    mar = float(cfg.get("risk", "mar", default=0.0))
    trading_days = int(cfg.get("risk", "trading_days_per_year", default=252))
    caps = cfg.get("risk", "caps", default=contract.CAPS) or contract.CAPS
    grace = int(cfg.get("risk", "coverage_grace_days", default=7))
    contract_id = cfg.get("risk", "formula_contract", default=contract.FORMULA_CONTRACT)
    gap_cap = int(cfg.get("risk", "max_gap_days", default=0) or 0)
    daily_ok = (not dry_run) and _has_table(conn, "fund_metric_daily")
    # 迁移 0056 新增的收益口径列：老库/测试桩可能还没有，写入端按存在性降级。
    has_basis_cols = _has_columns(conn, "fund_metric",
                                  ("return_basis", "basis_quality", "return_span_days", "dropped_obs"))
    has_basis_daily_cols = daily_ok and _has_columns(
        conn, "fund_metric_daily", ("return_basis", "basis_quality"))
    has_event_daily = daily_ok and _has_columns(
        conn, "fund_metric_daily", ("event_rows", "events_applied"))
    # 迁移 0059 的风险证据列：同上，老库/测试桩没有就降级写入。
    has_risk_cols = _has_columns(conn, "fund_metric",
                                 ("mdd_observed_only", "max_gap_days", "obs_freq_days",
                                  "risk_estimable", "risk_estimable_reason"))
    fee_pct = None
    if daily_ok:
        try:
            row = conn.execute(
                "SELECT recurring_fee_pct FROM fund_profile WHERE fcode=?", (fcode,)).fetchone()
            fee_pct = row["recurring_fee_pct"] if row else None
        except Exception:  # noqa: BLE001 - 画像表缺失不应阻断指标计算
            fee_pct = None

    written = 0
    skipped = 0
    dry: dict[int, dict[str, Any]] = {}
    undefined: list[str] = []
    for period_days in contract.PERIODS:
        if only_missing:
            hit = conn.execute(
                "SELECT 1 FROM fund_metric WHERE fcode=? AND period_days=? AND formula_contract=?",
                (fcode, period_days, contract_id)).fetchone()
            if hit:
                skipped += 1
                continue
        win = window_mod.build_window(series, period_days, as_of, grace,
                                      gap_cap or None)
        returns, basis, proxy_rows = window_mod.resolve_returns(win, win.anchor_row, events)
        # 无效窗口（空窗/点数不足/缺口/覆盖不足）不允许出数：短历史不得冒称长周期指标。
        fatal = [r for r in win.reasons
                 if r.startswith(("empty_window", "insufficient_points", "coverage_gap", "gap_exceeded"))]
        if not returns or fatal:
            metrics: dict[str, Any] = {
                "n_obs": win.n, "median_gap_days": win.median_gap_days, "p75_gap_days": win.p75_gap_days,
                "min_points_used": win.min_points_used,
                "undefined_reasons": win.reasons or ["no_returns"],
                "years": (round(win.span_days / 365.25, 4) if win.n > 1 else None),
                "total_return_pct": None, "annual_dec": None, "vol_dec": None,
                "positive_ratio_pct": None, "flat_ratio_pct": None,
                "non_negative_ratio_pct": None, "mdd_dec": None, "dd_duration_obs": None,
                "sharpe": None, "sharpe_t": None, "sortino": None, "calmar_dec": None,
                "var95_dec": None, "cvar5_dec": None, "raw_sharpe": None, "raw_sortino": None,
                "raw_calmar": None, "sharpe_cap_hit": 0, "sortino_cap_hit": 0, "calmar_cap_hit": 0,
            }
        else:
            # F-47 §7.2：年化跨度必须与收益序列同源。旧实现用 win.span_days（窗口边界锚点
            # 到末点），而收益序列可能从更晚的基期开始（无锚点、或首行被丢弃），分子区间
            # 比 D 长 → 年化被放大。return_span_days 只覆盖真正进入序列的那一段。
            span = win.return_span_days or win.span_days
            metrics = risk.compute(returns, span, risk_free_rate=rf, mar=mar,
                                   period_days=period_days, trading_days=trading_days, caps=caps)
            metrics["median_gap_days"] = win.median_gap_days
            metrics["p75_gap_days"] = win.p75_gap_days
            metrics["min_points_used"] = win.min_points_used
            metrics["undefined_reasons"] = list(metrics.get("undefined_reasons") or []) + win.reasons
        risk_meta = _risk_evidence(win, metrics, bool(fatal or not returns))
        metrics.update(risk_meta)
        reasons = metrics.get("undefined_reasons") or []
        if basis not in ("daily_growth_pct", "none"):
            reasons.append(f"return_basis:{basis}")
        if proxy_rows:
            reasons.append(f"proxy_rows:{proxy_rows}")
        if win.reconstructed_rows:
            reasons.append(f"growth_reconstructed:{win.reconstructed_rows}")
        # F-46：被丢弃的观测数必须显式记录。它同时是"数据不可比"的证据：
        # 丢弃越多，指标越依赖剩余观测，不能与完整序列同等对待。
        if win.dropped_obs:
            reasons.append(f"dropped_obs:{win.dropped_obs}")
        if basis == "price_return_proxy":
            reasons.append("return_basis_price_proxy")
        # F-46 §6.3（Stage 6.9）：拆分日按 0 收益处理，但"比例不像标准折算因子"的
        # 跳变必须留痕——否则一次可疑修订会被当成正常拆分，序列看起来更平滑。
        if win.split_events:
            reasons.append(f"split_events:{win.split_events}")
        if win.split_unproven:
            reasons.append(f"split_unproven:{win.split_unproven}")
        # F-94：事件真正改写了多少行、有多少条事件在窗口内没有落点。
        if win.event_returns:
            reasons.append(f"event_returns:{win.event_returns}")
        if win.events_orphan:
            reasons.append(f"events_orphan:{win.events_orphan}")
        # F-94 交付闸留痕：被闸掉的分红必须计数，否则"已接入事件"会掩盖"事件被忽略"。
        for _k in ("ignored_scaled_dividends", "ignored_split_dividends"):
            if event_meta.get(_k):
                reasons.append(f"{_k}:{event_meta[_k]}")
        undefined.extend(reasons)
        if dry_run:
            dry[period_days] = {**metrics, "undefined_reasons": reasons, "basis": basis,
                                "start_date": win.rows[0].nav_date if win.rows else None,
                                "end_date": win.rows[-1].nav_date if win.rows else None}
            continue
        # F-46 §6.5：口径与证据等级随指标一起落库（迁移 0056）。旧库/测试桩没有这些列
        # 时退回旧列清单，不因为缺列把整轮指标算崩。
        basis_meta = {"return_basis": basis, "basis_quality": window_mod.basis_quality(basis),
                      "return_span_days": win.return_span_days or None,
                      "dropped_obs": int(win.dropped_obs or 0),
                      "event_rows": int(win.event_returns or 0),
                      "events_applied": int(win.events_applied or 0)}
        cols = ["fcode", "period_days", "formula_contract", "nav_sig", "start_date", "end_date",
                "n_obs", "years", "total_return_pct", "annual_dec", "vol_dec",
                "positive_ratio_pct", "flat_ratio_pct", "non_negative_ratio_pct", "mdd_dec",
                "dd_duration_obs", "sharpe", "sharpe_t", "sortino", "calmar_dec", "var95_dec",
                "cvar5_dec", "raw_sharpe", "raw_sortino", "raw_calmar", "sharpe_cap_hit",
                "sortino_cap_hit", "calmar_cap_hit", "undefined_reasons_json", "computed_at",
                "median_gap_days", "min_points_used", "p75_gap_days"]
        vals: list[Any] = [
            fcode, period_days, contract_id, sig,
            win.rows[0].nav_date if win.rows else None,
            win.rows[-1].nav_date if win.rows else None, metrics.get("n_obs", 0), metrics.get("years"),
            metrics.get("total_return_pct"), metrics.get("annual_dec"), metrics.get("vol_dec"),
            metrics.get("positive_ratio_pct"), metrics.get("flat_ratio_pct"),
            metrics.get("non_negative_ratio_pct"), metrics.get("mdd_dec"),
            metrics.get("dd_duration_obs"), metrics.get("sharpe"), metrics.get("sharpe_t"),
            metrics.get("sortino"), metrics.get("calmar_dec"), metrics.get("var95_dec"),
            metrics.get("cvar5_dec"), metrics.get("raw_sharpe"), metrics.get("raw_sortino"),
            metrics.get("raw_calmar"), metrics.get("sharpe_cap_hit", 0),
            metrics.get("sortino_cap_hit", 0), metrics.get("calmar_cap_hit", 0),
            json.dumps(reasons, ensure_ascii=False), db.now_iso(),
            metrics.get("median_gap_days"), metrics.get("min_points_used"),
            metrics.get("p75_gap_days")]
        if has_basis_cols:
            cols += list(basis_meta)
            vals += [basis_meta[k] for k in basis_meta]
        if has_risk_cols:
            risk_cols = ("mdd_observed_only", "max_gap_days", "obs_freq_days",
                         "risk_estimable", "risk_estimable_reason")
            cols += list(risk_cols)
            vals += [metrics.get(k) for k in risk_cols]
        sql = ("INSERT INTO fund_metric(%s) VALUES(%s)"
               " ON CONFLICT(fcode, period_days, formula_contract) DO UPDATE SET %s"
               % (",".join(cols), ",".join("?" * len(cols)),
                  ",".join("%s=excluded.%s" % (c, c) for c in cols
                           if c not in ("fcode", "period_days", "formula_contract"))))
        conn.execute(sql, tuple(vals))
        if daily_ok and period_days in DAILY_PERIODS:
            _write_daily(conn, fcode, as_of, period_days, contract_id, metrics, fee_pct,
                         undefined=bool(fatal or not returns),
                         basis_meta=basis_meta if has_basis_daily_cols else None,
                         start_date=(win.rows[0].nav_date if win.rows else None),
                         end_date=(win.rows[-1].nav_date if win.rows else None))
        written += 1
    if dry_run:
        return {"fcode": fcode, "ok": True, "periods": len(dry), "dry": dry,
                "undefined": sorted(set(undefined)),
                "first": series[0].nav_date, "last": series[-1].nav_date, "nav_sig": sig}
    conn.commit()
    return {"fcode": fcode, "ok": True, "periods": written, "skipped": skipped,
            "undefined": sorted(set(undefined)),
            "first": series[0].nav_date, "last": series[-1].nav_date, "nav_sig": sig}


def _write_daily(conn, fcode: str, as_of: str, period_days: int, contract_id: str,
                 metrics: dict[str, Any], fee_pct: float | None, *, undefined: bool,
                 basis_meta: dict[str, Any] | None = None,
                 start_date: str | None = None, end_date: str | None = None) -> None:
    """写一行指标日快照（P1-7）。undefined=1 表示该窗口无效（不得当 0 参与统计）。"""
    cols = ["fcode", "as_of", "period_days", "formula_contract", "n_obs", "years",
            "total_return_pct", "annual_dec", "vol_dec", "sharpe", "sortino", "calmar_dec",
            "mdd_dec", "non_negative_ratio_pct", "fee_pct", "undefined", "computed_at"]
    vals: list[Any] = [
        fcode, as_of, period_days, contract_id, metrics.get("n_obs"), metrics.get("years"),
        metrics.get("total_return_pct"), metrics.get("annual_dec"), metrics.get("vol_dec"),
        metrics.get("sharpe"), metrics.get("sortino"), metrics.get("calmar_dec"),
        metrics.get("mdd_dec"), metrics.get("non_negative_ratio_pct"), fee_pct,
        1 if undefined else 0, db.now_iso()]
    # F-57：日快照必须自带门禁要用的正收益/平盘比例，否则 PIT 读取层只能拿 NULL，
    # 增强债榜会全池 positive:missing。旧库无列时跳过，不因为缺列把整轮指标算崩。
    if _has_columns(conn, "fund_metric_daily", ("positive_ratio_pct", "flat_ratio_pct")):
        cols += ["positive_ratio_pct", "flat_ratio_pct"]
        vals += [metrics.get("positive_ratio_pct"), metrics.get("flat_ratio_pct")]
    if basis_meta:
        cols += ["return_basis", "basis_quality"]
        vals += [basis_meta.get("return_basis"), basis_meta.get("basis_quality")]
        if _has_columns(conn, "fund_metric_daily", ("event_rows", "events_applied")):
            cols += ["event_rows", "events_applied"]
            vals += [basis_meta.get("event_rows"), basis_meta.get("events_applied")]
    # F-65：窗口起止日必须随日快照落库，否则下游只能拿 as_of 猜（那会伪造末日）。
    if _has_columns(conn, "fund_metric_daily", ("start_date", "end_date")):
        cols += ["start_date", "end_date"]
        vals += [start_date, end_date]
    sql = ("INSERT INTO fund_metric_daily(%s) VALUES(%s)"
           " ON CONFLICT(fcode, as_of, period_days, formula_contract) DO UPDATE SET %s"
           % (",".join(cols), ",".join("?" * len(cols)),
              ",".join("%s=excluded.%s" % (c, c) for c in cols
                       if c not in ("fcode", "as_of", "period_days", "formula_contract"))))
    conn.execute(sql, tuple(vals))


def market_as_of(conn, types=None) -> str | None:
    """全市场 as_of：本类型 universe 的净值日期最大值（避免用单只基金的日期当市场日）。

    types 走 fundtypes 注册表（ADR-077）；前缀表集中在一处，新增类型不会漏掉口径。
    """
    from .. import fundtypes
    prefixes = [p for code in fundtypes.resolve(types) for p in fundtypes.type_prefixes(code)]
    if not prefixes:
        return None
    clause = " OR ".join(["d2.type_text LIKE ?"] * len(prefixes))
    row = conn.execute(
        "SELECT MAX(n.nav_date) AS d FROM fund_nav_daily n JOIN src_directory d2 ON d2.code=n.fcode"
        " AND d2.business_date=(SELECT MAX(business_date) FROM src_directory)"
        f" WHERE {clause}", tuple(p + "%" for p in prefixes)).fetchone()
    return row["d"] if row and row["d"] else None