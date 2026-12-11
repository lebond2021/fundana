"""P0-2 最小公司行为事件（分红/拆分/折算）的落库与回填。

来源优先级：已抓取的 pingzhongdata（unitMoney 标记除息日 + Δacc−Δnav 推导金额）
> 其它供应商 > 管理人公告。任何未与独立公告核验的事件都不得标 VERIFIED。

不编造数据：金额只从真实净值序列推导，推导失败就给 CONFLICT 或 NULL；
「无记录」不能当成「没有分红」（state 里区分 no_event / not_covered / failed）。
"""
from __future__ import annotations

import gzip
import hashlib
from pathlib import Path
from typing import Any, Iterable

from .fetch import parsers

SOURCE = "em_pzd"
__all__ = ["events_from_text", "write_actions", "write_state", "backfill",
           "events_from_raw_sha"]


def _event_id(fcode: str, event_type: str, ex_date: str, source: str) -> str:
    raw = "|".join([fcode, event_type, ex_date, source])
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


def events_from_text(text: str) -> list[dict[str, Any]]:
    parsed = parsers.parse_pzd(text)
    return parsers.pzd_corporate_actions(parsers.pzd_nav_rows(parsed["nav"], parsed["acc"]))


def events_from_raw_sha(raw_root: Path, sha: str | None) -> list[dict[str, Any]] | None:
    """从已落盘的原始响应还原事件；raw 缺失返回 None（不能当成无事件）。"""
    if not sha:
        return None
    base = Path(raw_root)
    cand = [base / sha[:2] / (sha + ".gz"), base / "sha256" / sha[:2] / (sha + ".gz")]
    path = next((p for p in cand if p.exists()), None)
    if path is None:
        return None
    try:
        text = gzip.open(path, "rt", encoding="utf-8", errors="ignore").read()
    except OSError:
        return None
    try:
        return events_from_text(text)
    except parsers.ParseError:
        return None


def write_actions(conn, fcode: str, events: Iterable[dict[str, Any]], raw_sha256: str | None,
                  observed: str) -> dict[str, int]:
    """幂等写入事件；同一 (fcode, type, ex_date, source) 只保留一行，值变化则 revision+1。"""
    inserted = updated = 0
    for ev in events:
        eid = _event_id(fcode, ev["event_type"], ev["ex_date"], SOURCE)
        old = conn.execute(
            "SELECT cash_per_unit, split_factor FROM fund_corporate_action WHERE event_id=?",
            (eid,)).fetchone()
        if old is None:
            conn.execute(
                "INSERT INTO fund_corporate_action(event_id, fcode, event_type, ex_date,"
                " announced_at, cash_per_unit, split_factor, unit_basis, source, raw_sha256,"
                " observed_at, available_at, verification_status, revision, note)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (eid, fcode, ev["event_type"], ev["ex_date"], ev.get("announced_at"),
                 ev.get("cash_per_unit"), ev.get("split_factor"),
                 ev.get("unit_basis") or "pre_split", SOURCE, raw_sha256, observed,
                 ev["ex_date"], ev.get("verification_status") or "VENDOR_DECLARED", 1,
                 ev.get("note")))
            inserted += 1
            continue
        same = (old["cash_per_unit"] == ev.get("cash_per_unit")
                and old["split_factor"] == ev.get("split_factor"))
        if same:
            conn.execute(
                "UPDATE fund_corporate_action SET raw_sha256=?, observed_at=? WHERE event_id=?",
                (raw_sha256, observed, eid))
            continue
        conn.execute(
            "UPDATE fund_corporate_action SET cash_per_unit=?, split_factor=?,"
            " verification_status=?, raw_sha256=?, observed_at=?, revision=revision+1,"
            " supersedes_event_id=event_id WHERE event_id=?",
            (ev.get("cash_per_unit"), ev.get("split_factor"),
             ev.get("verification_status") or "VENDOR_DECLARED", raw_sha256, observed, eid))
        updated += 1
    return {"inserted": inserted, "updated": updated}


def write_state(conn, fcode: str, checked_at: str, status: str, n_events: int,
                nav_points: int | None, detail: str | None = None) -> None:
    conn.execute(
        "INSERT INTO fund_corporate_action_state(fcode, checked_at, status, n_events,"
        " nav_points, detail) VALUES(?,?,?,?,?,?)"
        " ON CONFLICT(fcode) DO UPDATE SET checked_at=excluded.checked_at,"
        " status=excluded.status, n_events=excluded.n_events,"
        " nav_points=excluded.nav_points, detail=excluded.detail",
        (fcode, checked_at, status, n_events, nav_points, detail))


def backfill(conn, codes: list[str], *, business_date: str, raw_root: Path | None = None,
             fetcher=None, dry_run: bool = False) -> dict[str, Any]:
    """优先用已落盘 raw 还原；raw 缺失才发一次请求。"""
    out = {"codes": len(codes), "ok": 0, "fail": 0, "from_raw": 0, "from_net": 0,
           "raw_missing": 0, "events": 0, "inserted": 0, "updated": 0, "no_event": 0,
           "conflict": 0, "dry_run": bool(dry_run), "failures": {}}
    if dry_run:
        out["samples"] = codes[:5]
        return out
    for code in codes:
        row = conn.execute(
            "SELECT raw_sha256 FROM src_pzd_profile WHERE code=?"
            " ORDER BY business_date DESC, observed_at DESC LIMIT 1", (code,)).fetchone()
        events = None
        if raw_root is not None:
            events = events_from_raw_sha(raw_root, row[0] if row else None)
            if events is not None:
                out["from_raw"] += 1
        if events is None:
            out["raw_missing"] += 1
            if fetcher is None:
                out["fail"] += 1
                out["failures"]["raw_missing"] = out["failures"].get("raw_missing", 0) + 1
                continue
            res = fetcher.get("em_pzd", key=code, force=True)
            if not res.business_ok:
                out["fail"] += 1
                k = res.status or "?"
                out["failures"][k] = out["failures"].get(k, 0) + 1
                continue
            try:
                events = events_from_text(res.text)
            except parsers.ParseError:
                out["fail"] += 1
                out["failures"]["parse_failed"] = out["failures"].get("parse_failed", 0) + 1
                continue
            out["from_net"] += 1
            out["ok"] += 1
            res_sha = res.raw_sha256
            n_nav = len(parsers.parse_pzd(res.text)["nav"])
            wr = write_actions(conn, code, events, res_sha, business_date)
            write_state(conn, code, business_date,
                        "events_found" if events else "no_event", len(events), n_nav)
            out["events"] += len(events)
            out["inserted"] += wr["inserted"]
            out["updated"] += wr["updated"]
            out["conflict"] += sum(1 for e in events if e["verification_status"] == "CONFLICT")
            if not events:
                out["no_event"] += 1
            continue
        out["ok"] += 1
        wr = write_actions(conn, code, events, row[0] if row else None, business_date)
        write_state(conn, code, business_date,
                    "events_found" if events else "no_event", len(events),
                    None, "backfilled from raw")
        out["events"] += len(events)
        out["inserted"] += wr["inserted"]
        out["updated"] += wr["updated"]
        out["conflict"] += sum(1 for e in events if e["verification_status"] == "CONFLICT")
        if not events:
            out["no_event"] += 1
    conn.commit()
    return out
