"""指标与输入的一致性校验（F-44）：输入变了，指标就不能继续当有效值。

为什么需要它：fund_metric 每行都有 `nav_sig`（净值序列指纹），但过去没有任何
代码在净值被撤销/修订/回补之后回头校验它。撤源预演里 508 条净值全部删除后，
9 条指标原样留在库里，继续被筛选和 API 当"当前有效指标"读。

本模块只做三件事：
  1. 找出输入已不可复现的指标行（end_date 行不存在，或 nav_sig 不匹配）；
  2. 把这些行**归档**到 fund_metric_invalid，再从 fund_metric 删除（读者自然读不到）；
  3. 能重算的立刻重算，重算不出来就让指标"不存在"，而不是留着旧值。

不做的事：不按 fcode 清空历史、不伪造历史指标、不改门禁阈值。
"""
from __future__ import annotations

from typing import Any, Iterable

from .. import db
from . import engine

INVALID_TABLE = "fund_metric_invalid"


def _has_table(conn, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
    return row is not None


def _key(row: dict[str, Any]) -> tuple[str, int, str]:
    return (row["fcode"], int(row["period_days"]), row["formula_contract"])


def missing_input_rows(conn, *, limit: int = 2000) -> list[dict[str, Any]]:
    """end_date 这一行净值在库里已经不存在 —— 输入被撤销/回滚的直接证据。

    纯 SQL、走 (fcode, nav_date) 索引，可以对全库跑；这是每次 daily 都会做的廉价检查。
    """
    if not _has_table(conn, "fund_metric"):
        return []
    rows = conn.execute(
        "SELECT m.fcode, m.period_days, m.formula_contract, m.end_date, m.nav_sig"
        " FROM fund_metric m WHERE m.end_date IS NOT NULL AND NOT EXISTS ("
        "   SELECT 1 FROM fund_nav_daily n"
        "   WHERE n.fcode=m.fcode AND n.nav_date=m.end_date)"
        " ORDER BY m.fcode, m.period_days LIMIT ?", (int(limit),)).fetchall()
    return [{"fcode": r[0], "period_days": r[1], "formula_contract": r[2],
             "end_date": r[3], "nav_sig": r[4], "reason": "input_row_missing"} for r in rows]


def sig_mismatch_rows(conn, codes: Iterable[str], *, limit: int = 2000) -> list[dict[str, Any]]:
    """净值序列还在，但内容已经变了（修订/回补/精度升级）→ nav_sig 对不上。

    逐只重算指纹是 O(序列长度)，只对本轮冻结池或显式给定的代码跑，不做全库扫描。
    """
    if not _has_table(conn, "fund_metric"):
        return []
    out: list[dict[str, Any]] = []
    for code in codes:
        rows = conn.execute(
            "SELECT period_days, formula_contract, end_date, nav_sig FROM fund_metric"
            " WHERE fcode=?", (code,)).fetchall()
        if not rows:
            continue
        for period_days, formula_contract, end_date, nav_sig in rows:
            if not end_date:
                continue
            series = engine.load_series(conn, code, end_date)
            if not series:
                out.append({"fcode": code, "period_days": period_days,
                            "formula_contract": formula_contract, "end_date": end_date,
                            "nav_sig": nav_sig, "reason": "input_row_missing"})
            elif engine.nav_signature(series) != nav_sig:
                out.append({"fcode": code, "period_days": period_days,
                            "formula_contract": formula_contract, "end_date": end_date,
                            "nav_sig": nav_sig, "reason": "nav_sig_mismatch"})
            if len(out) >= limit:
                return out
    return out


def _archive_copy_columns(conn) -> list[str]:
    live = [r[1] for r in conn.execute("PRAGMA table_info(fund_metric)")]
    arch = {r[1] for r in conn.execute("PRAGMA table_info(%s)" % INVALID_TABLE)}
    return [c for c in live if c in arch]


def archive(conn, rows: Iterable[dict[str, Any]], *, reason: str | None = None,
            now: str | None = None) -> int:
    """整行搬进 fund_metric_invalid 并从 fund_metric 删除（保留历史计算证据）。"""
    if not _has_table(conn, INVALID_TABLE):
        return 0
    cols = _archive_copy_columns(conn)
    if not cols:
        return 0
    now = now or db.now_iso()
    moved = 0
    for row in rows:
        key = _key(row)
        sel = ",".join(cols)
        cur = conn.execute(
            "INSERT INTO %s(%s, invalid_at, invalid_reason)"
            " SELECT %s, ?, ? FROM fund_metric"
            " WHERE fcode=? AND period_days=? AND formula_contract=?"
            % (INVALID_TABLE, sel, sel),
            (now, reason or row.get("reason") or "input_changed", *key))
        if cur.rowcount:
            moved += cur.rowcount
            conn.execute(
                "DELETE FROM fund_metric WHERE fcode=? AND period_days=? AND formula_contract=?",
                key)
    conn.commit()
    return moved


def repair(conn, cfg, rows: Iterable[dict[str, Any]], *, as_of: str | None,
           archive_first: bool = True) -> dict[str, Any]:
    """归档失效行后按当前净值重算；重算不出就让它保持"不存在"。"""
    rows = list(rows)
    codes = sorted({r["fcode"] for r in rows})
    archived = archive(conn, rows) if archive_first else 0
    recomputed = 0
    failed: list[str] = []
    for code in codes:
        try:
            res = engine.compute_fund(conn, cfg, code, as_of or db.today_cn())
        except Exception as exc:                             # noqa: BLE001
            failed.append("%s:%s" % (code, str(exc)[:80]))
            continue
        if res.get("ok"):
            recomputed += 1
    return {"archived": archived, "recomputed": recomputed, "failed": failed,
            "codes": len(codes)}


def sweep(conn, cfg, *, as_of: str | None, codes: Iterable[str] | None = None,
          sig_limit: int = 0) -> dict[str, Any]:
    """一次完整的一致性巡检：先廉价查输入缺失，再（可选）抽样校验指纹。"""
    rows = missing_input_rows(conn)
    if codes and sig_limit:
        known = {_key(r) for r in rows}
        extra = [r for r in sig_mismatch_rows(conn, codes, limit=sig_limit)
                 if _key(r) not in known]
        rows.extend(extra)
    if not rows:
        return {"stale": 0, "archived": 0, "recomputed": 0, "failed": [],
                "by_reason": {}}
    by_reason: dict[str, int] = {}
    for r in rows:
        by_reason[r["reason"]] = by_reason.get(r["reason"], 0) + 1
    res = repair(conn, cfg, rows, as_of=as_of)
    return {"stale": len(rows), "by_reason": by_reason, **res}

def rebuild(conn, cfg, *, as_of: str, codes: list[str] | None = None,
            archive_reason: str = "basis_reset", limit: int | None = None,
            dry_run: bool = False,
            contracts: list[str] | None = None) -> dict[str, Any]:
    """按给定 as_of 整体重建当前指标（P0-3）。

    场景：生产 2026-12-09 21:30 事故把当前指标表从 12-08 basis 改成了 12-04
    basis（74,331 行，其中 69,975 个新键、3,041 个键的业务值被改）。部署新代码
    只能阻止再次发生，不能自动把旧污染修回来——必须显式重建。

    做法：把要重建的基金当前指标整行搬进 fund_metric_invalid（保留历史证据），
    再按 as_of 重算。算不出来的基金就让指标不存在（筛选会如实少人），
    不用旧值兜底。
    """
    from . import engine as engine_mod

    if codes is None:
        rows = conn.execute(
            "SELECT DISTINCT fcode FROM fund_metric ORDER BY fcode").fetchall()
        codes = [r[0] for r in rows]
    if limit:
        codes = codes[:int(limit)]
    out = {"as_of": as_of, "codes": len(codes), "archived": 0, "recomputed": 0,
           "failed": 0, "no_nav": 0, "dry_run": bool(dry_run), "failures": []}
    if not codes:
        return out
    for i in range(0, len(codes), 200):
        chunk = codes[i:i + 200]
        placeholders = ",".join("?" * len(chunk))
        existing = [dict(r) for r in conn.execute(
            "SELECT fcode, period_days, formula_contract FROM fund_metric"
            " WHERE fcode IN (%s)" % placeholders, chunk)]
        if contracts:
            # 换公式契约时只归档"要重建的那一版"，旧契约行留在原表供历史
            # publication / 旧榜单复盘使用。默认 None 保持旧行为（整体重建）。
            keep = {str(c) for c in contracts}
            existing = [r for r in existing if str(r.get("formula_contract")) in keep]
        if existing and not dry_run:
            out["archived"] += archive(conn, existing, reason=archive_reason)
        for code in chunk:
            try:
                res = engine_mod.compute_fund(conn, cfg, code, as_of, dry_run=dry_run)
            except Exception as exc:                              # noqa: BLE001
                out["failed"] += 1
                if len(out["failures"]) < 20:
                    out["failures"].append({"fcode": code, "error": str(exc)[:160]})
                continue
            if res.get("ok"):
                out["recomputed"] += 1
            else:
                out["no_nav"] += 1
        if not dry_run:
            conn.commit()
    return out
