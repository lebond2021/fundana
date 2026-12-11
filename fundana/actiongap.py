"""F-94 公司行为缺失发现队列（corporate_action_gap）。

背景：事件表 fund_corporate_action 只记"已确认的"分红/拆分；净值序列里明显发生
分红却查不到事件的基金日，过去没有任何持久化记录，于是总收益要么沿用累计净值差
（口径混合），要么按价格代理（低估收益）。本模块把这些日子变成可跟踪工单：

  detected → confirmed_event / amount_unknown / conflict / not_event /
             insufficient_evidence → resolved

硬约束：
* 只读净值与已登记事件推理，**不发请求、不写正式收益**；
* 队列里的 implied_amount 仅供人工核对，任何计算路径都不得引用；
* 状态变更 append-only 写 corporate_action_gap_revision，不覆盖历史判断。
"""
from __future__ import annotations

import hashlib
import math
from typing import Any, Iterable

STATUSES = ("detected", "confirmed_event", "amount_unknown", "conflict",
            "not_event", "insufficient_evidence", "resolved")
FINAL = ("confirmed_event", "not_event", "resolved")
SIGNALS = ("acc_divergence", "split_jump", "unit_only_drop", "weekly_gap")

# 触发阈值：低于此值视为四舍五入噪声，不建工单。
MIN_IMPLIED_PER_SHARE = 0.0015      # 元/份（≈0.15% of 1 元净值）
SPLIT_LOG_RATIO = 0.30              # |ln(unit_ratio/acc_ratio)| 超过 0.30 ≈ 份额变化 35%
UNIT_ONLY_DROP = 0.005              # 只有单位净值、跌幅 >0.5% 且无累计净值可比


def _gap_id(fcode: str, day: str, signal: str) -> str:
    raw = "|".join([str(fcode), str(day), str(signal)])
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


def _f(value) -> float | None:
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def candidate_codes(conn, *, limit: int = 200, boards: Iterable[str] | None = None) -> list[str]:
    """优先正式榜与 accum_proxy（这两类最容易因事件缺失算错），再补周频。"""
    out: list[str] = []
    seen: set[str] = set()

    def _add(code) -> None:
        code = str(code or "").strip()
        if code and code not in seen:
            seen.add(code)
            out.append(code)

    try:
        # screen_pick 自己没有 created_at：运行时间在 screen_run 上
        rows = conn.execute(
            "SELECT p.fcode FROM screen_pick p JOIN screen_run r ON r.run_id=p.run_id"
            " WHERE p.run_id=(SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1)"
            " ORDER BY p.board, p.rank").fetchall()
        for r in rows:
            _add(r[0])
    except Exception:                                            # noqa: BLE001
        pass
    try:
        rows = conn.execute(
            "SELECT DISTINCT fcode FROM fund_metric WHERE period_days=365"
            " AND return_basis='accum_proxy' ORDER BY fcode").fetchall()
        for r in rows:
            _add(r[0])
    except Exception:                                            # noqa: BLE001
        pass
    return out[:limit]


def _registered(conn, fcode: str, day: str) -> bool:
    try:
        row = conn.execute(
            "SELECT 1 FROM fund_corporate_action WHERE fcode=? AND ex_date=? LIMIT 1",
            (fcode, day)).fetchone()
        return bool(row)
    except Exception:                                            # noqa: BLE001
        return False


def detect(conn, *, codes: Iterable[str] | None = None, as_of: str | None = None,
           lookback_days: int = 60, limit: int = 30, priority_of=None) -> list[dict[str, Any]]:
    """从净值序列里找"疑似有事件、但事件表没有"的基金日（不改库）。"""
    codes = list(codes) if codes is not None else candidate_codes(conn, limit=limit * 4)
    limit = max(1, min(int(limit), 50))
    out: list[dict[str, Any]] = []
    for fcode in codes:
        if len(out) >= limit:
            break
        rows = conn.execute(
            "SELECT nav_date, unit_nav, acc_nav FROM fund_nav_daily"
            " WHERE fcode=? AND nav_date<=COALESCE(?, nav_date)"
            " AND nav_date>=date(COALESCE(?, 'now'), ?) AND unit_nav IS NOT NULL"
            " ORDER BY nav_date DESC LIMIT 400",
            (fcode, as_of, as_of, "-%d days" % int(lookback_days))).fetchall()
        if len(rows) < 2:
            continue
        rows = list(reversed(rows))
        for prev, cur in zip(rows, rows[1:]):
            if len(out) >= limit:
                break
            day = str(cur[0])[:10]
            unit, prev_unit = _f(cur[1]), _f(prev[1])
            acc, prev_acc = _f(cur[2]), _f(prev[2])
            if not unit or not prev_unit:
                continue
            if _registered(conn, fcode, day):
                continue
            gap = None
            if acc is not None and prev_acc is not None:
                d_unit = unit - prev_unit
                d_acc = acc - prev_acc
                implied = d_acc - d_unit
                unit_ratio = unit / prev_unit
                acc_ratio = acc / prev_acc if prev_acc else None
                # 份额折算/拆分优先判：单位净值近乎腰斩、累计净值不动时
                # implied 会等于"被砍掉的那一半"，先当分红就永远查不到事件。
                if (acc_ratio and acc_ratio > 0 and unit_ratio > 0
                        and abs(math.log(unit_ratio / acc_ratio)) > SPLIT_LOG_RATIO):
                    gap = {"signal": "split_jump", "raw_value": round(unit_ratio, 6),
                           "raw_unit": "factor", "amount_unknown": 1,
                           "implied_amount": None}
                elif implied >= MIN_IMPLIED_PER_SHARE:
                    gap = {"signal": "acc_divergence", "raw_value": round(implied, 6),
                           "raw_unit": "per_share", "amount_unknown": 0,
                           "implied_amount": round(max(implied, 0.0), 6)}
                else:
                    continue
                gap.update({"nav_change": round(d_unit, 6), "acc_change": round(d_acc, 6)})
            else:
                d_unit = unit - prev_unit
                if abs(d_unit) / prev_unit < UNIT_ONLY_DROP:
                    continue
                gap = {"signal": "unit_only_drop", "raw_value": round(d_unit, 6),
                       "raw_unit": "per_share", "amount_unknown": 1,
                       "implied_amount": None, "nav_change": round(d_unit, 6),
                       "acc_change": None}
            gap.update({"gap_id": _gap_id(fcode, day, gap["signal"]), "fcode": fcode,
                        "date": day, "prev_date": str(prev[0])[:10],
                        "candidate_ex_date": day, "priority": int(priority_of(fcode))
                        if priority_of else 3})
            out.append(gap)
    return out


def record(conn, gaps: Iterable[dict[str, Any]], *, source: str = "em_b1",
           observed_at: str, available_at: str | None = None) -> dict[str, int]:
    """幂等入队。已有终态（confirmed_event/not_event/resolved）不覆盖，只加尝试计数。"""
    stats = {"inserted": 0, "repeated": 0, "skipped_final": 0}
    now = observed_at
    for g in gaps:
        gid = g.get("gap_id") or _gap_id(g["fcode"], g["date"], g["signal"])
        old = conn.execute(
            "SELECT status, revision FROM corporate_action_gap WHERE gap_id=?",
            (gid,)).fetchone()
        if old is None:
            conn.execute(
                "INSERT INTO corporate_action_gap(gap_id, fcode, date, prev_date,"
                " candidate_ex_date, signal, raw_value, raw_unit, nav_change, acc_change,"
                " implied_amount, amount_unknown, source, raw_sha256, observed_at,"
                " available_at, priority, attempts, status, event_id, note, revision,"
                " created_at, updated_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (gid, g["fcode"], g["date"], g.get("prev_date"), g.get("candidate_ex_date"),
                 g["signal"], g.get("raw_value"), g.get("raw_unit"), g.get("nav_change"),
                 g.get("acc_change"), g.get("implied_amount"), int(g.get("amount_unknown", 1)),
                 g.get("source") or source, g.get("raw_sha256"), now, available_at,
                 int(g.get("priority") or 3), 0, "detected", None, None, 1, now, now))
            conn.execute(
                "INSERT INTO corporate_action_gap_revision(gap_id, revision, status,"
                " amount_unknown, event_id, note, actor, created_at)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (gid, 1, "detected", int(g.get("amount_unknown", 1)), None,
                 "detect", "actiongap", now))
            stats["inserted"] += 1
            continue
        if old[0] in FINAL:
            conn.execute("UPDATE corporate_action_gap SET attempts=attempts+1,"
                         " updated_at=? WHERE gap_id=?", (now, gid))
            stats["skipped_final"] += 1
            continue
        conn.execute(
            "UPDATE corporate_action_gap SET raw_value=COALESCE(?, raw_value),"
            " implied_amount=COALESCE(?, implied_amount), observed_at=?,"
            " available_at=COALESCE(?, available_at), attempts=attempts+1, updated_at=?"
            " WHERE gap_id=?",
            (g.get("raw_value"), g.get("implied_amount"), now, available_at, now, gid))
        stats["repeated"] += 1
    return stats


def resolve(conn, gap_id: str, status: str, *, note: str | None = None,
            event_id: str | None = None, actor: str = "manual",
            at: str | None = None) -> dict[str, Any]:
    if status not in STATUSES:
        raise ValueError("unknown status: %s" % status)
    row = conn.execute("SELECT revision, amount_unknown FROM corporate_action_gap"
                       " WHERE gap_id=?", (gap_id,)).fetchone()
    if row is None:
        raise KeyError("gap not found: %s" % gap_id)
    rev = int(row[0]) + 1
    now = at or ""
    amount_unknown = 0 if event_id else row[1]
    conn.execute("UPDATE corporate_action_gap SET status=?, note=?, event_id=COALESCE(?,"
                 " event_id), amount_unknown=?, revision=?, updated_at=? WHERE gap_id=?",
                 (status, note, event_id, amount_unknown, rev, now, gap_id))
    conn.execute("INSERT INTO corporate_action_gap_revision(gap_id, revision, status,"
                 " amount_unknown, event_id, note, actor, created_at)"
                 " VALUES(?,?,?,?,?,?,?,?)",
                 (gap_id, rev, status, amount_unknown, event_id, note, actor, now))
    return {"gap_id": gap_id, "status": status, "revision": rev}


def summary(conn) -> dict[str, Any]:
    rows = conn.execute("SELECT status, COUNT(*) FROM corporate_action_gap"
                        " GROUP BY status").fetchall()
    by_status = {str(r[0]): int(r[1]) for r in rows}
    by_signal = {str(r[0]): int(r[1]) for r in conn.execute(
        "SELECT signal, COUNT(*) FROM corporate_action_gap GROUP BY signal").fetchall()}
    oldest = conn.execute("SELECT MIN(date) FROM corporate_action_gap WHERE status='detected'"
                          ).fetchone()
    return {"total": sum(by_status.values()), "by_status": by_status,
            "by_signal": by_signal,
            "amount_unknown": int(conn.execute(
                "SELECT COUNT(*) FROM corporate_action_gap WHERE amount_unknown=1"
            ).fetchone()[0]),
            "oldest_detected": oldest[0] if oldest else None,
            "note": "队列中的金额只作核对线索，不参与任何正式收益计算"}
