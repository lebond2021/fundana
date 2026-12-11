"""F-72 修复：债券持仓跨季度污染的重采集与 canonical 重写。

背景（Stage 6.11 P0-1）：东财 type=zqcc（不带 year）一次返回最近若干季度，
旧 parse_zqcc 把整段 content 的行全记成第一个块的报告期，于是 Q1/Q2 的持仓行
被写成 Q3。生产证据：2026Q3 有 147,513 行，其中 66,017 行与更早期间完全相同的
(bond_code, pct_nav, market_value_wan) 三元组（5,450 只基金）。003155 的
019792 99.57% 这样单行异常就是「Q3 真行 + Q1 旧行」混在一起造成的。

本模块只做两件事：
1. 用真实 year 分页重新采集，按季替换 src_zqcc_holding 的该季行（不编造数据）；
2. 把这些季的 src 行重写进 canonical fund_holding_bond（删除该季旧行后重插，
   bond_class 用 fuse.style.classify_bond_name 重新判定）。
"""
from __future__ import annotations

from typing import Any, Iterable

from . import collect as collect_mod
from .fuse.style import classify_bond_name
from .fetch.http import Fetcher

__all__ = ["contaminated_codes", "rewrite_canonical", "repair_codes"]


def contaminated_codes(conn, *, period: str = "2026Q3", limit: int | None = None) -> list[str]:
    """当期存在「与更早期间完全相同行」的基金 → 该基金当期被跨季污染。"""
    rows = conn.execute(
        "SELECT DISTINCT a.code FROM src_zqcc_holding a"
        " WHERE a.report_period=? AND EXISTS ("
        "   SELECT 1 FROM src_zqcc_holding b WHERE b.code=a.code"
        "     AND b.report_period<a.report_period AND b.bond_code=a.bond_code"
        "     AND b.pct_nav=a.pct_nav AND b.market_value_wan=a.market_value_wan)"
        " ORDER BY a.code", (period,)).fetchall()
    codes = [r[0] for r in rows]
    return codes[:limit] if limit else codes


def rewrite_canonical(conn, code: str, periods: Iterable[str]) -> int:
    """用 src_zqcc_holding 重写某基金若干报告期的 canonical 持仓行。"""
    n = 0
    for period in periods:
        conn.execute("DELETE FROM fund_holding_bond WHERE fcode=? AND report_period=?",
                     (code, period))
        rows = conn.execute(
            "SELECT bond_code, bond_name, pct_nav, market_value_wan, raw_sha256"
            " FROM src_zqcc_holding WHERE code=? AND report_period=?",
            (code, period)).fetchall()
        payload = [(code, period, r[0], r[1], r[2], r[3],
                    classify_bond_name(r[1], r[0]), r[4]) for r in rows]
        if payload:
            conn.executemany(
                "INSERT INTO fund_holding_bond(fcode, report_period, bond_code, bond_name,"
                " pct_nav, market_value_wan, bond_class, raw_sha256) VALUES(?,?,?,?,?,?,?,?)"
                " ON CONFLICT(fcode, report_period, bond_code) DO UPDATE SET"
                " bond_name=excluded.bond_name, pct_nav=excluded.pct_nav,"
                " market_value_wan=excluded.market_value_wan, bond_class=excluded.bond_class",
                payload)
        n += len(payload)
    return n


def repair_codes(cfg, conn, codes: list[str], *, year: int, fetcher: Fetcher | None = None,
                 dry_run: bool = False, rewrite: bool = True) -> dict[str, Any]:
    """对给定基金重采 year 页（按季替换）并重写 canonical。dry_run 不发请求。"""
    out = {"codes": len(codes), "ok": 0, "fail": 0, "rows": 0, "canonical_rows": 0,
           "periods": 0, "dry_run": bool(dry_run), "failures": {}, "samples": []}
    if dry_run:
        out["samples"] = codes[:5]
        return out
    own = fetcher is None
    if own:
        fetcher = Fetcher(cfg, conn, "holdings-repair-%s" % year)
    try:
        for code in codes:
            res = collect_mod.collect_zqcc_year(fetcher, code, year, force=True, replace=True)
            if not res.get("ok"):
                out["fail"] += 1
                key = res.get("status", "?")
                out["failures"][key] = out["failures"].get(key, 0) + 1
                continue
            out["ok"] += 1
            out["rows"] += res.get("rows", 0)
            out["periods"] += res.get("periods", 0)
            if rewrite:
                periods = [str(year) + "Q%d" % q for q in range(1, 5)]
                out["canonical_rows"] += rewrite_canonical(conn, code, periods)
        if rewrite:
            conn.commit()
    finally:
        if own and getattr(fetcher, "session", None) is not None:
            fetcher.session.close()
    return out
