"""F-84：数据集日期语义清单。

问题背景：概览页曾同时显示「正式净值日 2026-12-10」与「指标日 2026-12-04」，
榜单页却按 2026-12-10 的横截面展示，JSON 里 current.metric_as_of 又写 2026-12-10。
三者不是同一个东西：

* **发布冻结值**（publication.nav_as_of / metric_as_of）—— 那一轮真正发出去的日期，
  不可变，历史报告必须按它解释。
* **当前横截面可用值**（MAX(nav_date)、MAX(end_date)<=as_of）—— 库内现在能算到的日期，
  可能比发布值新（增量未发布）或旧（发布后才补齐）。
* **写入/可得时间**（available_at）—— 数据何时落库，用于判断陈旧度，不是业务日期。

本模块只做**读**，把每个数据集的 scope / as_of / available_at / source / version /
是否冻结 逐项列出来，供 API 与 UI 使用。禁止用 MAX(nav_date) 或 today 回填业务日期。
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from . import db as db_mod

# 数据集键 -> 中文名。顺序即 UI 展示顺序。
LABELS = {
    "nav": "净值",
    "metric": "风险指标（365 天横截面）",
    "metric_daily": "日频指标",
    "pool": "基金池与生命周期",
    "screen": "筛选运行",
    "publication": "已发布报告",
    "coverage": "覆盖证据",
    "holdings": "持仓（季报）",
    "fees": "费率",
    "forward": "前瞻观察",
}

FROZEN = {"publication", "pool", "screen", "coverage"}


def _has_table(conn, name: str) -> bool:
    return bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def _has_column(conn, table: str, column: str) -> bool:
    try:
        return any(r[1] == column for r in conn.execute("PRAGMA table_info(%s)" % table))
    except Exception:                                          # noqa: BLE001
        return False


def _scalar(conn, sql: str, params=()):
    try:
        row = conn.execute(sql, params).fetchone()
    except Exception:                                          # noqa: BLE001
        return None
    if row is None:
        return None
    return row[0]


def _lag_days(as_of: str | None, ref: str | None) -> int | None:
    if not as_of or not ref:
        return None
    try:
        return (date.fromisoformat(str(ref)[:10]) - date.fromisoformat(str(as_of)[:10])).days
    except ValueError:
        return None


def _dataset(key: str, *, scope: str, as_of: str | None, available_at: str | None,
             source: str, version: str | None, frozen_value: str | None,
             note: str | None = None, ref_date: str | None = None,
             extra: dict | None = None) -> dict:
    frozen = key in FROZEN
    status = "unknown"
    if as_of:
        status = "frozen" if (frozen and frozen_value == as_of) else "current"
        if frozen_value and as_of != frozen_value:
            status = "drift"
    item = {
        "dataset": key,
        "label": LABELS.get(key, key),
        "scope": scope,
        "as_of": as_of,
        "available_at": available_at,
        "source": source,
        "version": version,
        "frozen": frozen,
        "frozen_value": frozen_value,
        "frozen_matches": (None if not frozen_value else as_of == frozen_value),
        "lag_days": _lag_days(as_of, ref_date),
        "status": status,
        "note": note,
    }
    if extra:
        item.update(extra)
    return item


def inventory(conn, cfg=None, *, publication: dict | None = None,
              business_date: str | None = None) -> dict[str, Any]:
    """返回所有数据集的日期语义清单。

    publication：可传入已查好的 publication 行（dict），否则内部取最新 committed。
    business_date：参照日（一般是最近一次 screen_run.business_date），用于算陈旧度。
    """
    warnings: list[str] = []

    if publication is None:
        publication = {}
        if _has_table(conn, "publication"):
            row = conn.execute(
                # F-115：这里必须带上 context_id —— F-92 让池绑定发布上下文后，池的 as_of
                # 完全依赖这一列；漏选会让生产 UI 一直显示"基金池与生命周期：没有可用的
                # as_of"并把冻结池标成 unbound（2026-12-13 17:46 实测）。
                "SELECT publication_id, generation, created_at, nav_as_of, metric_as_of,"
                " status, coverage_as_of, coverage_pct, coverage_qualified, coverage_basis,"
                " context_id, coverage_evidence_id"
                " FROM publication WHERE status='committed'"
                " ORDER BY generation DESC LIMIT 1").fetchone()
            if row:
                publication = dict(row)
    pub_nav = (publication or {}).get("nav_as_of")
    pub_metric = (publication or {}).get("metric_as_of")

    if business_date is None and _has_table(conn, "screen_run"):
        business_date = _scalar(
            conn, "SELECT business_date FROM screen_run ORDER BY created_at DESC LIMIT 1")

    contract = None
    try:
        contract = (cfg or {}).get("risk", "formula_contract", default=None)
    except Exception:                                          # noqa: BLE001
        contract = None

    items: list[dict] = []

    # 1) 净值：库内最新日 vs 发布冻结日
    nav_max = _scalar(conn, "SELECT MAX(nav_date) FROM fund_nav_daily") \
        if _has_table(conn, "fund_nav_daily") else None
    items.append(_dataset(
        "nav",
        scope="全库 fund_nav_daily（所有来源、所有状态）",
        as_of=nav_max, available_at=None, source="多源采集（tx/dj/eid/em）",
        version=None, frozen_value=pub_nav, ref_date=business_date,
        note=("库内最新净值日晚于已发布净值日，差额部分尚未发布"
              if pub_nav and nav_max and str(nav_max) > str(pub_nav) else None)))

    # 2) 风险指标：当前横截面（end_date<=发布净值日，避免 lookahead）
    metric_as_of = None
    metric_avail = None
    metric_rows = None
    if _has_table(conn, "fund_metric"):
        cond = "period_days=365"
        params: list = []
        if contract:
            cond += " AND formula_contract=?"
            params.append(contract)
        cut = pub_nav or nav_max
        if cut:
            metric_as_of = _scalar(
                conn, "SELECT MAX(end_date) FROM fund_metric WHERE " + cond + " AND end_date<=?",
                tuple(params + [cut]))
            metric_rows = _scalar(
                conn, "SELECT COUNT(*) FROM fund_metric WHERE " + cond + " AND end_date=?",
                tuple(params + [metric_as_of])) if metric_as_of else None
        if _has_column(conn, "fund_metric", "computed_at"):
            metric_avail = _scalar(
                conn, "SELECT MAX(computed_at) FROM fund_metric WHERE " + cond + " AND end_date=?",
                tuple(params + [metric_as_of])) if metric_as_of else None
    items.append(_dataset(
        "metric",
        scope="fund_metric period_days=365，end_date<=发布净值日",
        as_of=metric_as_of, available_at=metric_avail,
        source="本项目计算（window/risk）", version=contract,
        frozen_value=pub_metric, ref_date=pub_nav,
        note=("发布记录写 metric_as_of=%s，库内同口径最大 end_date=%s"
              % (pub_metric, metric_as_of)) if pub_metric and metric_as_of != pub_metric else None,
        extra={"rows": metric_rows}))

    # 3) 日频指标
    md_as_of = md_avail = None
    if _has_table(conn, "fund_metric_daily"):
        md_as_of = _scalar(conn, "SELECT MAX(as_of) FROM fund_metric_daily")
        if _has_column(conn, "fund_metric_daily", "computed_at"):
            md_avail = _scalar(conn, "SELECT MAX(computed_at) FROM fund_metric_daily WHERE as_of=?",
                               (md_as_of,)) if md_as_of else None
    items.append(_dataset(
        "metric_daily",
        scope="fund_metric_daily（按日截面，PK 含 as_of）",
        as_of=md_as_of, available_at=md_avail, source="本项目计算",
        version=contract, frozen_value=None, ref_date=pub_nav,
        note="日频表用于时序诊断，不作为发布口径"))

    # 4) 基金池与生命周期
    # F-92（§7.2）：池必须绑定**发布记录的 context_id**，不能"回退最新上下文"——
    # 最新上下文往往属于一次还没发布的候选轮（生产 12-11 的失败轮就是），
    # 拿它冒充冻结池会让"发布池 12-10 / 池 12-11"同时出现。发布上下文缺失、
    # 库里没有该上下文、或没有冻结证据时一律 unbound/unverified。
    def _ctx_row(context_id: str | None) -> dict:
        if not context_id or not _has_table(conn, "run_context_v2"):
            return {}
        row = conn.execute(
            "SELECT context_id, business_date, created_at, completed_at, universe_size,"
            " coverage_pct, universe_hash, coverage_evidence_id, coverage_evidence_json"
            " FROM run_context_v2 WHERE context_id=? LIMIT 1", (str(context_id),)).fetchone()
        return dict(row) if row else {}

    pub_ctx_id = (publication or {}).get("context_id")
    pool_ctx = _ctx_row(pub_ctx_id)
    pool_extra: dict[str, Any] = {"context_id": pool_ctx.get("context_id"),
                                  "universe_size": pool_ctx.get("universe_size"),
                                  "binding": "publication.context_id"}
    pool_note = None
    if not pub_ctx_id:
        pool_note = "发布记录没有 context_id：池日期无法绑定到发布快照"
        pool_extra["binding"] = "unbound"
    elif not pool_ctx:
        pool_note = "发布上下文 %s 在库内不存在（不可逆的历史缺失）" % str(pub_ctx_id)[:12]
        pool_extra["binding"] = "unbound"
    else:
        ev_id = pool_ctx.get("coverage_evidence_id")
        if not ev_id and "coverage_evidence_json" not in pool_ctx:
            pool_note = "发布上下文建在覆盖证据之前，没有冻结证据"
            pool_extra["binding"] = "unverified"
    item = _dataset(
        "pool",
        scope="universe_scope_v2（发布冻结的 included/pool/lifecycle）",
        as_of=(pool_ctx or {}).get("business_date"),
        available_at=(pool_ctx or {}).get("completed_at") or (pool_ctx or {}).get("created_at"),
        source="采集 + 生命周期分类", version=(pool_ctx or {}).get("universe_hash"),
        frozen_value=(pool_ctx or {}).get("business_date"), ref_date=business_date,
        note=pool_note, extra=pool_extra)
    if pool_extra["binding"] in ("unbound", "unverified"):
        # 不合格的绑定不能显示成 frozen：状态直说拿不到冻结值
        item["status"] = "unbound"
    items.append(item)

    # 4b) 当前候选（未发布）：单独一条，绝不与冻结池混用
    cand = {}
    if _has_table(conn, "run_context_v2"):
        row = conn.execute(
            "SELECT context_id, business_date, created_at, universe_size, coverage_pct"
            " FROM run_context_v2 ORDER BY created_at DESC LIMIT 1").fetchone()
        cand = dict(row) if row else {}
    if cand and str(cand.get("context_id")) != str(pub_ctx_id):
        items.append(_dataset(
            "pool_candidate",
            scope="run_context_v2 最近一次构建（**未发布候选**，不是冻结口径）",
            as_of=cand.get("business_date"), available_at=cand.get("created_at"),
            source="采集 + 生命周期分类", version=None, frozen_value=None,
            ref_date=business_date,
            note="候选轮上下文：只用于解释'当前采到哪一天'，不得当作发布快照",
            extra={"context_id": cand.get("context_id"),
                   "universe_size": cand.get("universe_size"),
                   "published_context_id": pub_ctx_id}))

    # 5) 筛选运行
    sr = {}
    if _has_table(conn, "screen_run"):
        row = conn.execute(
            "SELECT run_id, business_date, created_at, nav_as_of, metric_as_of, status,"
            " screen_contract, universe_count, base_pass_count FROM screen_run"
            " ORDER BY created_at DESC LIMIT 1").fetchone()
        if row:
            sr = dict(row)
    items.append(_dataset(
        "screen",
        scope="screen_run 最近一次运行（决策与榜单）",
        as_of=(sr or {}).get("nav_as_of"), available_at=(sr or {}).get("created_at"),
        source="规则筛选", version=(sr or {}).get("screen_contract"),
        frozen_value=(sr or {}).get("nav_as_of"), ref_date=business_date,
        extra={"run_id": (sr or {}).get("run_id"),
               "business_date": (sr or {}).get("business_date"),
               "universe_count": (sr or {}).get("universe_count")}))

    # 6) 已发布报告
    items.append(_dataset(
        "publication",
        scope="publication（不可变发布记录）",
        as_of=pub_nav, available_at=(publication or {}).get("created_at"),
        source="publish", version=(publication or {}).get("generation"),
        frozen_value=pub_nav, ref_date=business_date,
        extra={"generation": (publication or {}).get("generation"),
               "publication_id": (publication or {}).get("publication_id"),
               "metric_as_of": pub_metric,
               "coverage_qualified": (publication or {}).get("coverage_qualified")}))

    # 7) 覆盖证据
    # F-92：必须引用**已发布那一代**的上下文。旧实现取"库里最新 run_context"，
    # 于是 12-11 21:30 被门禁拦下的那轮（unqualified）被显示成 frozen/12-11，
    # 而 /coverage/status 对同一份库回答 unverified/coverage_evidence_missing。
    cov_as_of = cov_avail = cov_status = cov_evidence_id = None
    cov_extra: dict[str, Any] = {"has_evidence": False}
    cov_ctx_id = (publication or {}).get("context_id")
    if not cov_ctx_id and (publication or {}).get("publication_id") and _has_table(
            conn, "publication") and _has_column(conn, "publication", "context_id"):
        cov_ctx_id = _scalar(conn, "SELECT context_id FROM publication WHERE publication_id=?",
                             ((publication or {}).get("publication_id"),))
    if _has_table(conn, "run_context_v2") and _has_column(
            conn, "run_context_v2", "coverage_evidence_json"):
        row = None
        if cov_ctx_id:
            row = conn.execute(
                "SELECT coverage_as_of, coverage_evidence_json, coverage_evidence_id"
                " FROM run_context_v2 WHERE context_id=?", (cov_ctx_id,)).fetchone()
        if row is None:
            row = conn.execute(
                "SELECT coverage_as_of, coverage_evidence_json, coverage_evidence_id"
                " FROM run_context_v2 ORDER BY created_at DESC LIMIT 1").fetchone()
        if row:
            cov_as_of, cov_evidence_id = row[0], row[2]
            if row[1]:
                try:
                    import json as _json
                    ev = _json.loads(row[1])
                    cov_status = ev.get("status")
                    cov_avail = ev.get("computed_at")
                    cov_extra["has_evidence"] = True
                    cov_extra["blocked_by"] = list(ev.get("blocked_by") or [])
                except Exception:                              # noqa: BLE001
                    cov_status = None
    if not cov_extra["has_evidence"]:
        # 0064 之前的上下文没有冻结证据：日期就是"没有"，不能显示成合格日期
        cov_extra.update({
            "status": "unverified",
            "status_reason": "该上下文建于 0064 之前，没有冻结覆盖证据（coverage_evidence_json 为 NULL）",
        })
    elif cov_status and cov_status != "qualified":
        # 证据冻结了、但当日不满足发布资格：既不是 frozen（可发布），也不是 unverified（无证据）
        cov_extra.update({
            "status": "unqualified",
            "status_reason": "覆盖证据已冻结但当日不满足发布资格（evidence_status=%s）" % cov_status,
        })
    items.append(_dataset(
        "coverage",
        scope="run_context_v2.coverage_evidence_json（同日同快照）",
        as_of=cov_as_of, available_at=cov_avail, source="coverage_evidence",
        version="coverage-evidence-2026.12.2", frozen_value=cov_as_of,
        ref_date=business_date,
        note=("证据未冻结：as_of 为空表示没有可引用的覆盖日期，"
              "不等于当天覆盖合格" if not cov_extra["has_evidence"]
              else ("证据存在但不合格：as_of 是证据的目标日，不是已发布净值日"
                    if cov_extra.get("status") == "unqualified" else None)),
        extra={**cov_extra, "evidence_id": cov_evidence_id,
               "evidence_status": cov_status}))

    # 8) 持仓
    hold_period = hold_avail = None
    if _has_table(conn, "fund_holding_bond"):
        hold_period = _scalar(conn, "SELECT MAX(report_period) FROM fund_holding_bond")
    if _has_table(conn, "src_zqcc_holding"):
        hold_avail = _scalar(conn, "SELECT MAX(observed_at) FROM src_zqcc_holding")
    items.append(_dataset(
        "holdings",
        scope="fund_holding_bond（季报持仓：完整/前五大，按披露口径标注）",
        as_of=hold_period, available_at=hold_avail, source="基金季报（src_zqcc_holding）",
        version=None, frozen_value=None, ref_date=business_date,
        note="报告期是业务日期，观察时间是抓取时间，两者不可互换；"
             "只披露前五大的期次不能当作完整前十大"))

    # 9) 费率
    fee_as_of = None
    if _has_table(conn, "fund_fee_meta"):
        fee_as_of = _scalar(conn, "SELECT MAX(observed_at) FROM fund_fee_meta")
    items.append(_dataset(
        "fees",
        scope="fund_fee_meta / fund_fee_tier",
        as_of=fee_as_of, available_at=fee_as_of, source="供应商页面", version=None,
        frozen_value=None, ref_date=business_date))

    # 10) 前瞻
    fwd_as_of = fwd_avail = None
    if _has_table(conn, "forward_observation"):
        fwd_as_of = _scalar(conn, "SELECT MAX(end_date) FROM forward_observation"
                                   " WHERE status='matured'")
        fwd_avail = _scalar(conn, "SELECT MAX(computed_at) FROM forward_observation")
    items.append(_dataset(
        "forward",
        scope="forward_observation（按 cohort 冻结）",
        as_of=fwd_as_of, available_at=fwd_avail, source="本项目计算", version=None,
        frozen_value=None, ref_date=business_date,
        note="只有 matured 行有 end_date；未到期记 PENDING"))

    for it in items:
        if it["status"] == "drift":
            warnings.append("%s：库内 %s 与冻结 %s 不一致"
                            % (it["label"], it["as_of"], it["frozen_value"]))
        if it["as_of"] is None and it["dataset"] in ("nav", "metric", "pool"):
            warnings.append("%s：没有可用的 as_of" % it["label"])

    return {
        "generated_at": datetime.now(db_mod.CN).isoformat(timespec="seconds"),
        "business_date": business_date,
        "publication": {
            "publication_id": (publication or {}).get("publication_id"),
            "generation": (publication or {}).get("generation"),
            "nav_as_of": pub_nav,
            "metric_as_of": pub_metric,
            "created_at": (publication or {}).get("created_at"),
        },
        "datasets": items,
        "warnings": warnings,
    }
