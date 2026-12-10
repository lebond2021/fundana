"""指标的 point-in-time 取数（F-08）。

问题：fund_metric 每个 (fcode, period_days, contract) 只保留最新一期，
筛选时若直接读它，历史日期看到的其实是"今天重算出来的结果"。仅凭
end_date <= as_of 并不能证明当时可见：end_date 是窗口末日，不是计算日，
一次事后重算同样会把 end_date 落在过去。

本模块把三张表分成三类证据，并且只承认前两类是"真实历史快照"：

* snapshot —— fund_metric_snapshot 里 as_of 当天的行（审计专用 PIT 快照）
* daily    —— fund_metric_daily 里 as_of 当天的行（日更落盘快照）
* recomputed —— 只有 fund_metric 最新一期，按 end_date<=as_of 过滤；标为降级，
  并单独统计"end_date>as_of"的 lookahead 行数（这类必须剔除，绝不能进筛选）

调用方拿到 meta 之后可以自行决定：降级是否阻断、是否需要告警。
"""
from __future__ import annotations

from typing import Any

SNAPSHOT_TABLE = "fund_metric_snapshot"
DAILY_TABLE = "fund_metric_daily"
LATEST_TABLE = "fund_metric"

SOURCE_SNAPSHOT = "snapshot"
SOURCE_DAILY = "daily"
SOURCE_RECOMPUTED = "recomputed"
SOURCE_NONE = "none"

MODES = ("auto", "snapshot", "recomputed")


def _has_table(conn, name: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _columns(conn, name: str) -> set[str]:
    try:
        return {r[1] for r in conn.execute("PRAGMA table_info(%s)" % name)}
    except Exception:                                  # noqa: BLE001 - 缺表
        return set()


def _empty_meta(as_of: str, mode: str) -> dict[str, Any]:
    return {"as_of": as_of, "mode": mode, "source": SOURCE_NONE, "rows": 0, "codes": 0,
            "degraded": True, "lookahead_rows": 0, "lookahead_codes": 0,
            "snapshot_rows": 0, "daily_rows": 0, "reason": "no_metric_rows"}


def load_as_of(conn, as_of: str, formula_contract: str) -> tuple[dict[str, dict[int, dict[str, Any]]], dict[str, Any]]:
    """读 as_of 当天的真实快照。snapshot 优先于 daily（前者专为 PIT 审计生成）。"""
    as_of = str(as_of)[:10]
    meta = _empty_meta(as_of, "snapshot")
    metrics: dict[str, dict[int, dict[str, Any]]] = {}
    if _has_table(conn, SNAPSHOT_TABLE):
        cols = _columns(conn, SNAPSHOT_TABLE)
        extra = ""
        if "total_return_pct" in cols:
            extra += ", total_return_pct"
        rows = conn.execute(
            "SELECT fcode, period_days, start_date, end_date, n_obs, years, annual_dec, vol_dec,"
            " mdd_dec, sharpe, sortino, calmar_dec, positive_ratio_pct,"
            " non_negative_ratio_pct, flat_ratio_pct, computed_at" + extra +
            " FROM " + SNAPSHOT_TABLE +
            " WHERE as_of=? AND formula_contract=?", (as_of, formula_contract)).fetchall()
        for r in rows:
            d = dict(r)
            metrics.setdefault(d.pop("fcode"), {})[d.pop("period_days")] = d
        meta["snapshot_rows"] = len(rows)
    if not metrics and _has_table(conn, DAILY_TABLE):
        rows = conn.execute(
            "SELECT fcode, period_days, n_obs, years, total_return_pct, annual_dec, vol_dec,"
            " sharpe, sortino, calmar_dec, mdd_dec, non_negative_ratio_pct, fee_pct,"
            " undefined, computed_at FROM " + DAILY_TABLE +
            " WHERE as_of=? AND formula_contract=? AND COALESCE(undefined,0)=0",
            (as_of, formula_contract)).fetchall()
        for r in rows:
            d = dict(r)
            metrics.setdefault(d.pop("fcode"), {})[d.pop("period_days")] = d
        meta["daily_rows"] = len(rows)
    if metrics:
        meta["source"] = SOURCE_SNAPSHOT if meta["snapshot_rows"] else SOURCE_DAILY
        meta["rows"] = sum(len(v) for v in metrics.values())
        meta["codes"] = len(metrics)
        meta["degraded"] = False
        meta["reason"] = "as_of_snapshot"
    return metrics, meta


def load_latest(conn, as_of: str, formula_contract: str) -> tuple[dict[str, dict[int, dict[str, Any]]], dict[str, Any]]:
    """最新一期指标，只保留 end_date<=as_of 的行；越界行计入 lookahead 并剔除。"""
    as_of = str(as_of)[:10]
    meta = _empty_meta(as_of, "recomputed")
    meta["source"] = SOURCE_RECOMPUTED
    meta["reason"] = "latest_table_only"
    if not _has_table(conn, LATEST_TABLE):
        return {}, meta
    metrics: dict[str, dict[int, dict[str, Any]]] = {}
    lookahead_rows = 0
    lookahead_codes: set[str] = set()
    for r in conn.execute("SELECT * FROM " + LATEST_TABLE + " WHERE formula_contract=?",
                          (formula_contract,)):
        d = dict(r)
        end = str(d.get("end_date") or "")[:10]
        if end and end > as_of:
            lookahead_rows += 1
            lookahead_codes.add(d["fcode"])
            continue
        metrics.setdefault(d["fcode"], {})[d["period_days"]] = d
    meta["rows"] = sum(len(v) for v in metrics.values())
    meta["codes"] = len(metrics)
    meta["lookahead_rows"] = lookahead_rows
    meta["lookahead_codes"] = len(lookahead_codes)
    meta["degraded"] = True
    return metrics, meta


def resolve(conn, as_of: str, formula_contract: str, *, mode: str = "auto"
            ) -> tuple[dict[str, dict[int, dict[str, Any]]], dict[str, Any]]:
    """按 mode 取指标。

    auto       —— 有 as_of 快照就用快照，没有才降级到最新一期（degraded=True）
    snapshot   —— 只认快照；没有就返回空集 + reason=no_snapshot（调用方按阻断处理）
    recomputed —— 强制用最新一期（仅限"当前交易日"这类确实没有快照的场景）
    """
    mode = (mode or "auto").lower()
    if mode not in MODES:
        raise ValueError("pit_mode_invalid: %s" % mode)
    if mode == "recomputed":
        return load_latest(conn, as_of, formula_contract)
    metrics, meta = load_as_of(conn, as_of, formula_contract)
    if metrics:
        return metrics, meta
    if mode == "snapshot":
        meta["reason"] = "no_snapshot"
        meta["source"] = SOURCE_NONE
        return {}, meta
    metrics, meta = load_latest(conn, as_of, formula_contract)
    if not metrics:
        # 一张表都没给出可用行：别谎称"重算可用"，让门禁能明确判成无指标。
        meta["source"] = SOURCE_NONE
        meta["reason"] = "no_metric_rows"
    return metrics, meta
