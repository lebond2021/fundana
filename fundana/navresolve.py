"""把"未证实日期"的净值行交给带供应商日期的来源复核（Stage 6.6 / P0-2）。

B1 全市场快照只给 showday 两个标签，平盘基金（cur == prev）从响应本身
无法判断"今天披露了但没涨"还是"今天还没披露、返回的仍是旧值"。这类行以
flat_unproven 写入 fund_nav_daily，仅作为**观测**保存：

- 它们不覆盖已有强证据（collect 的 ON CONFLICT 只升不降）；
- 最新一日若仍是未证实，不作为指标终点（metrics.engine.load_series）；
- 覆盖率的 confirmed 口径单独统计（universe._evidence_block）。

本模块提供复核通道：tx_nav（腾讯）响应里字段 8 是供应商自报的净值日期。
命中条件 = 供应商日期 == 该行 nav_date 且单位净值在 1e-4 内一致 → 升级为
provider_dated；否则保留未证实。**数值相同但日期不同不算命中**——不同日期
同值是债基常态，不能当同日证据。
"""
from __future__ import annotations

import sqlite3
from typing import Any, Iterable

from .fetch import parsers

UNPROVEN = ("flat_unproven", "unproven_no_reference")
PROVEN = "provider_dated"
TOL = 1e-4
DEFAULT_BATCH = 40
DEFAULT_MAX_CODES = 3000
# 批量源：url 模板用 {codes}，一次请求可查多只（腾讯 v_jj<code> 多行响应）。
# 单只源 tx_nav 的模板是 jj{code}，把逗号列表塞进 key 只会得到一只。
BATCH_SOURCES = {"tx_nav": "tx_nav_batch"}


def _has_evidence_col(conn: sqlite3.Connection) -> bool:
    try:
        return any(r[1] == "date_evidence"
                   for r in conn.execute("PRAGMA table_info(fund_nav_daily)"))
    except sqlite3.Error:
        return False


def unresolved_codes(conn: sqlite3.Connection, nav_date: str, *,
                     limit: int | None = None) -> list[str]:
    if not _has_evidence_col(conn):
        return []
    sql = ("SELECT DISTINCT fcode FROM fund_nav_daily"
           " WHERE nav_date=? AND date_evidence IN ('flat_unproven','unproven_no_reference')"
           " ORDER BY fcode")
    if limit:
        sql += " LIMIT %d" % int(limit)
    return [r[0] for r in conn.execute(sql, (nav_date,))]


def confirm(conn: sqlite3.Connection, fetcher: Any, nav_date: str, *,
            codes: Iterable[str] | None = None, source: str = "tx_nav",
            batch: int = DEFAULT_BATCH, max_codes: int = DEFAULT_MAX_CODES,
            dry_run: bool = False) -> dict[str, Any]:
    """复核未证实行；返回统计。任何单批失败都只记错误，不影响其它批次。"""
    todo = list(codes) if codes is not None else unresolved_codes(conn, nav_date,
                                                                  limit=max_codes)
    stats = {"nav_date": nav_date, "source": source, "candidates": len(todo),
             "requests": 0, "resolved": 0, "date_mismatch": 0, "value_mismatch": 0,
             "not_returned": 0, "errors": [], "dry_run": bool(dry_run)}
    if not todo or not _has_evidence_col(conn):
        stats["ok"] = True
        return stats
    for i in range(0, len(todo), batch):
        chunk = todo[i:i + batch]
        batch_source = BATCH_SOURCES.get(source, source)
        try:
            if batch_source != source:
                res = fetcher.get(batch_source, key=chunk[0],
                                  variables={"codes": ",".join("jj" + c for c in chunk)})
            else:
                res = fetcher.get(source, key=",".join(chunk))
            stats["requests"] += 1
            parsed = parsers.parse_tx_nav(res.text)
        except Exception as exc:                                  # noqa: BLE001
            stats["errors"].append({"codes": chunk[:3], "error": str(exc)[:200]})
            continue
        rows = parsed["rows"]
        for code in chunk:
            obs = rows.get(code)
            if not obs:
                stats["not_returned"] += 1
                continue
            if str(obs["nav_date"]) != str(nav_date):
                stats["date_mismatch"] += 1
                continue
            cur = conn.execute(
                "SELECT unit_nav FROM fund_nav_daily WHERE fcode=? AND nav_date=?",
                (code, nav_date)).fetchone()
            if cur is None or cur[0] is None or abs(float(cur[0]) - float(obs["unit_nav"])) > TOL:
                stats["value_mismatch"] += 1
                continue
            if not dry_run:
                conn.execute(
                    "UPDATE fund_nav_daily SET date_evidence=?"
                    " WHERE fcode=? AND nav_date=?"
                    " AND date_evidence IN ('flat_unproven','unproven_no_reference')",
                    (PROVEN, code, nav_date))
            stats["resolved"] += 1
    if not dry_run:
        conn.commit()
    stats["ok"] = not stats["errors"] or stats["resolved"] > 0
    stats["unresolved"] = stats["candidates"] - stats["resolved"]
    return stats
