"""运维健康：僵尸 run 回收、净值缺口队列、日更健康快照（P0）。

三块都只动观测/记账，不碰任何基金指标，也不改筛选口径。

1. reap() —— 僵尸 run 回收。
   run 只有 running/success/failed 三态。进程被 OOM、容器被重启、调度器在
   执行中被 SIGKILL 时，run 永远停在 running：前端一直挂"运行中"，看门狗
   也分不清"真的在跑"和"三小时前就死了"。判据用 run.heartbeat_at（RunStages
   每落一条阶段刷新），超过 stale_run_minutes 没心跳即回收为 abandoned。

2. 净值缺口队列 —— 跨多日停机后，中间交易日的缺口只对最近一次筛选的
   base_pass 候选回补（collect.nav_backfill_max_funds），超出部分过去既不入库
   也不排队，下一轮仍然不知道谁缺。这里把 (fcode, gap_date) 显式入队，
   记录尝试次数与最后状态，日更开跑时优先消费。

3. snapshot() —— /api/v1/health/daily 的数据面：最近一次日更、当前在跑的
   run、净值有效日滞后、最近一次发布与门禁、调度器心跳、缺口队列积压。
   每项都带 status/evidence，前端只做展示，不重算口径。
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any

from . import db, freshness, fundtypes, runcontext
from .config import Config

DEFAULT_STALE_MINUTES = 45
DEFAULT_NAV_LAG_WARN_DAYS = 2
# §十一：连续无新有效净值日 / 长期无新成功发布的"该变红"阈值（自然日，含周末；
# 双窗口日更下正常不会连续 5 天毫无前进）。
DEFAULT_NAV_STALE_FAIL_DAYS = 5
DEFAULT_PUBLISH_STALE_FAIL_DAYS = 5
DEFAULT_HEARTBEAT_MAX_AGE_S = 900
# F-111：单轮墙钟上限。成功轮实测 291s，静默僵尸 run 291023s（≈4850 min）。
# 心跳只要还在刷，旧实现就永远 ok（没有上限）；这里给一个不依赖心跳的独立判据。
DEFAULT_MAX_RUN_MINUTES = 180


# ── 1. 僵尸 run 回收 ─────────────────────────────────────────
def stale_minutes(cfg) -> int:
    try:
        value = int(cfg.get("ops", "stale_run_minutes", default=DEFAULT_STALE_MINUTES))
    except (TypeError, ValueError):
        value = DEFAULT_STALE_MINUTES
    return max(5, value)


def stale_runs(conn, minutes: int, now: datetime | None = None) -> list[dict[str, Any]]:
    """心跳超时、仍标着 running 的 run。只读，不修改。"""
    now = now or datetime.now(db.CN)
    cutoff = (now - timedelta(minutes=minutes)).isoformat(timespec="seconds")
    rows = conn.execute(
        "SELECT run_id, mode, started_at, heartbeat_at FROM run"
        " WHERE status='running' AND COALESCE(heartbeat_at, started_at) < ?"
        " ORDER BY started_at", (cutoff,)).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        beat = db.parse_ts(row["heartbeat_at"] or row["started_at"])
        out.append({
            "run_id": row["run_id"],
            "mode": row["mode"],
            "started_at": row["started_at"],
            "heartbeat_at": row["heartbeat_at"],
            "silent_minutes": round((now - beat).total_seconds() / 60.0, 1) if beat else None,
        })
    return out


def reap(conn, minutes: int, now: datetime | None = None,
         dry_run: bool = False) -> list[dict[str, Any]]:
    """把心跳超时的 running run 标成 abandoned。

    返回被回收的清单（dry_run 时只返回将被回收的）。状态只从 running 出发，
    不会覆盖 success/failed；abandon_reason 写明沉默时长，事后可对照
    run_stage 的最后一条定位卡点。
    """
    now = now or datetime.now(db.CN)
    victims = stale_runs(conn, minutes, now=now)
    if dry_run or not victims:
        return victims
    stamp = now.isoformat(timespec="seconds")
    for item in victims:
        reason = "heartbeat_silent_%smin" % item["silent_minutes"]
        cur = conn.execute(
            "UPDATE run SET status='abandoned', finished_at=?, abandon_reason=?, notes=?"
            " WHERE run_id=? AND status='running'",
            (stamp, reason, "看门狗回收：心跳停止 %s 分钟" % item["silent_minutes"],
             item["run_id"]),
        )
        if cur.rowcount:
            item["abandon_reason"] = reason
    conn.commit()
    return victims


# ── 2. 净值缺口队列 ─────────────────────────────────────────
def enqueue_gaps(conn, gaps, *, now: datetime | None = None,
                 reason: str | None = None, priority: int = 100,
                 context_id: str | None = None) -> int:
    """把 (fcode, gap_date) 缺口入队；已存在的只刷新原因/优先级，不重置尝试次数。

    gaps 接受 (fcode, gap_date) 二元组序列。返回新入队条数。
    优先级越小越先取：1 = 影响正式榜的当天缺口，50 = 从未有净值的探测。
    """
    now = now or datetime.now(db.CN)
    stamp = now.isoformat(timespec="seconds")
    added = 0
    for fcode, gap_date in gaps:
        if not fcode or not gap_date:
            continue
        exists = conn.execute("SELECT 1 FROM nav_gap_queue WHERE fcode=? AND gap_date=?",
                              (str(fcode), str(gap_date))).fetchone() is not None
        conn.execute(
            "INSERT INTO nav_gap_queue(fcode, gap_date, attempts, first_seen_at,"
            " reason, priority, context_id) VALUES(?,?,0,?,?,?,?)"
            " ON CONFLICT(fcode, gap_date) DO UPDATE SET"
            " reason=COALESCE(excluded.reason, nav_gap_queue.reason),"
            " priority=MIN(nav_gap_queue.priority, excluded.priority),"
            " context_id=COALESCE(excluded.context_id, nav_gap_queue.context_id)",
            (str(fcode), str(gap_date), stamp, reason, int(priority), context_id))
        added += 0 if exists else 1
    conn.commit()
    return added


def mark_gap(conn, fcode: str, gap_date: str, status: str,
             resolved: bool = False, now: datetime | None = None,
             max_attempts: int = 5, backoff_base_min: int = 60,
             backoff_max_min: int = 24 * 60) -> None:
    """记录一次缺口尝试结果：累加次数、写退避时间，到上限标 gave_up_at。

    gave_up 只表示"不再自动重试"，记录仍留在队里、仍计入未解决缺口统计
    （resolved_at 保持 NULL）——放弃重试不等于缺口已解决。
    """
    now = now or datetime.now(db.CN)
    stamp = now.isoformat(timespec="seconds")
    conn.execute(
        "UPDATE nav_gap_queue SET attempts=attempts+1, last_attempt_at=?, last_status=?,"
        " resolved_at=CASE WHEN ? THEN ? ELSE resolved_at END"
        " WHERE fcode=? AND gap_date=?",
        (stamp, status, 1 if resolved else 0, stamp, str(fcode), str(gap_date)),
    )
    row = conn.execute("SELECT attempts, resolved_at FROM nav_gap_queue"
                       " WHERE fcode=? AND gap_date=?",
                       (str(fcode), str(gap_date))).fetchone()
    if row and row["resolved_at"] is None:
        attempts = int(row["attempts"] or 0)
        if attempts >= max(1, int(max_attempts)):
            conn.execute("UPDATE nav_gap_queue SET gave_up_at=?, next_attempt_at=NULL"
                         " WHERE fcode=? AND gap_date=?",
                         (stamp, str(fcode), str(gap_date)))
        else:
            delay = min(int(backoff_max_min),
                        int(backoff_base_min) * (2 ** max(0, attempts - 1)))
            nxt = (now + timedelta(minutes=delay)).isoformat(timespec="seconds")
            conn.execute("UPDATE nav_gap_queue SET next_attempt_at=?"
                         " WHERE fcode=? AND gap_date=?",
                         (nxt, str(fcode), str(gap_date)))
    conn.commit()


def gap_stats(conn, now: datetime | None = None) -> dict[str, Any]:
    """缺口队列统计。resolved_7d 以 now 为基准（默认真实当前时间），便于测试固定时钟。"""
    now = now or datetime.now(db.CN)
    row = conn.execute(
        "SELECT COUNT(*) AS open_n, MIN(gap_date) AS oldest, MAX(attempts) AS max_attempts"
        " FROM nav_gap_queue WHERE resolved_at IS NULL").fetchone()
    resolved_7d = conn.execute(
        "SELECT COUNT(*) FROM nav_gap_queue WHERE resolved_at IS NOT NULL"
        " AND resolved_at >= ?",
        ((now - timedelta(days=7)).isoformat(timespec="seconds"),),
    ).fetchone()[0]
    # gave_up 单独计数但**仍算未解决**：放弃重试不等于缺口已解决。
    gave_up = int(conn.execute(
        "SELECT COUNT(*) FROM nav_gap_queue WHERE resolved_at IS NULL"
        " AND gave_up_at IS NOT NULL").fetchone()[0] or 0)
    by_reason = {r[0] or "unknown": int(r[1]) for r in conn.execute(
        "SELECT reason, COUNT(*) FROM nav_gap_queue WHERE resolved_at IS NULL"
        " GROUP BY reason ORDER BY reason")}
    due = int(conn.execute(
        "SELECT COUNT(*) FROM nav_gap_queue WHERE resolved_at IS NULL"
        " AND gave_up_at IS NULL AND (next_attempt_at IS NULL OR next_attempt_at <= ?)",
        (now.isoformat(timespec="seconds"),)).fetchone()[0] or 0)
    # 按披露日历的状态分布：due 才是真的该回补；not_expected 是"这一天本来就不披露"，
    # not_due 是"还没到下一披露日"。两者都不从队列里删除，仍计入未解决。
    by_state: dict[str, int] = {}
    if _has_gap_state(conn):
        by_state = {r[0] or "unchecked": int(r[1]) for r in conn.execute(
            "SELECT gap_state, COUNT(*) FROM nav_gap_queue WHERE resolved_at IS NULL"
            " GROUP BY gap_state ORDER BY gap_state")}
    # due_now 的两种口径必须分开（Stage 6.4 §十一）：
    #   due_by_time  —— 只按 next_attempt_at 是否到期算。老队列 next_attempt_at 全 NULL，
    #                   于是"全部未解决缺口"都被算成到期（2,096），不是真的该重试；
    #   due_by_state —— 披露日历判出来的 state='due'，才是"今天确实该去回补"的数量（765）。
    # 有日历状态时 due_now 取状态口径；没有（老库/未跑日历）才退回时间口径。
    due_by_state: int | None = None
    if by_state:
        due_by_state = int(conn.execute(
            "SELECT COUNT(*) FROM nav_gap_queue WHERE resolved_at IS NULL"
            " AND gave_up_at IS NULL AND gap_state='due'").fetchone()[0] or 0)
    return {
        "open": int(row["open_n"] or 0),
        "oldest_gap_date": row["oldest"],
        "max_attempts": int(row["max_attempts"] or 0),
        "resolved_7d": int(resolved_7d or 0),
        "gave_up": gave_up,
        "due_now": due_by_state if due_by_state is not None else due,
        "due_by_time": due,
        "due_by_state": due_by_state,
        "by_reason": by_reason,
        "by_state": by_state,
    }


GAP_REASONS = ("missing_on_as_of", "historical_gap", "never_nav")
# 分类配额：当天缺口优先（影响本轮发布），历史缺口给定保底额度，never_nav 少而稳。
# 份额只是"初始额度"，没填满的余额会按有效优先级重新分配，所以某一类为空时不会浪费。
GAP_SHARES_DEFAULT = {"missing_on_as_of": 0.50, "historical_gap": 0.30, "never_nav": 0.20}
GAP_AGING_DAYS = 3          # 每等待 3 天，有效优先级提升 1
GAP_AGING_MAX_BONUS = 18    # 上限：historical(20)-18=2，仍低于当天缺口(1)，不会喧宾夺主
GAP_SKIP_STATES = ("not_due", "not_expected")
# Stage 6.3 §十：状态之外必须再记「凭什么这么判」。not_expected 如果是靠历史间隔
# 推断出来的，只能算 suspected，必须保留复核机会；只有日历/披露节奏本身可证的
# （周末、周更星期几、清盘）才算 confirmed。unknown 表示没有日历证据，按固定
# 周期复核，既不会被永久排除，也不会高频请求。
GAP_EVIDENCE_LEVELS = ("confirmed", "suspected", "unknown")
GAP_SUSPECTED_RECHECK_DAYS = 7
GAP_UNKNOWN_RECHECK_DAYS = 7
GAP_INACTIVE_RECHECK_DAYS = 30


def _has_gap_state(conn) -> bool:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(nav_gap_queue)")}
    return "gap_state" in cols


def _has_gap_evidence(conn) -> bool:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(nav_gap_queue)")}
    return {"evidence_level", "next_check_at", "recheck_reason"} <= cols


def _gap_evidence(klass: str, state: str, reason: str | None,
                  cadence_wd: int | None, expected, as_of: str) -> tuple[str, str, str]:
    """把 (披露节奏, 缺口状态) 翻译成证据等级与下次复核日。

    返回 (level, evidence_code, next_check_iso)。只描述证据强度，不改三态本身：
    due 仍然会被消费，not_expected 仍然不进本轮配额（suspected 到期后例外）。
    """
    from datetime import date as _date

    base = _date.fromisoformat(str(as_of)[:10])

    def _iso(day, fallback_days: int) -> str:
        if isinstance(day, _date):
            return day.isoformat()
        return (base + timedelta(days=fallback_days)).isoformat()

    if state == "due":
        return "confirmed", "calendar_due", base.isoformat()
    if state == "not_due":
        if klass in ("daily", "weekly") and expected is not None:
            return "confirmed", "before_expected_date", _iso(expected, 7)
        return "unknown", "no_calendar_evidence", _iso(None, GAP_UNKNOWN_RECHECK_DAYS)
    # not_expected：按可证程度分层
    if klass == "daily":
        return "confirmed", "weekend_no_disclosure", _iso(None, GAP_SUSPECTED_RECHECK_DAYS)
    if klass == "weekly" and cadence_wd is not None:
        return "confirmed", "weekly_cadence_weekday", _iso(expected, GAP_SUSPECTED_RECHECK_DAYS)
    if klass == "lifecycle_pending" and reason == "not_active":
        return "confirmed", "lifecycle_inactive", _iso(None, GAP_INACTIVE_RECHECK_DAYS)
    if klass == "lifecycle_pending":
        return "suspected", "lifecycle_" + str(reason or "pending"), _iso(expected, GAP_SUSPECTED_RECHECK_DAYS)
    return ("suspected", "inferred_" + str(reason or "unknown"),
            _iso(expected, GAP_SUSPECTED_RECHECK_DAYS))


def refresh_gap_states(conn, *, as_of, lookback_days: int = 180,
                       grace_days: int | None = None,
                       limit: int | None = None) -> dict[str, Any]:
    """按披露日历给未解决缺口打状态：due / not_due / not_expected。

    只写 schedule_class / gap_state / state_reason / state_checked_at 四列，
    不动 attempts、next_attempt_at、gave_up_at，也不删行。
    历史披露节奏按 as_of 之前的数据推断（PIT），不会用未来净值反推应披露日。
    """
    from . import navcadence as nc

    asof = str(as_of)[:10]
    has_state = _has_gap_state(conn)
    has_evidence = _has_gap_evidence(conn)
    sql = ("SELECT fcode, gap_date FROM nav_gap_queue WHERE resolved_at IS NULL"
           " ORDER BY fcode, gap_date")
    if limit:
        sql += " LIMIT %d" % max(1, int(limit))
    rows = [dict(r) for r in conn.execute(sql)]
    if not rows:
        return {"as_of": asof, "checked": 0, "by_state": {}, "by_class": {},
                "updated": 0}
    codes = sorted({str(r["fcode"]) for r in rows})
    hist = nc.load_histories(conn, codes, asof, lookback_days)
    meta = nc.load_meta(conn, codes)
    kw = {"grace_days": int(grace_days)} if grace_days is not None else {}
    cls: dict[str, dict[str, Any]] = {}
    for code in codes:
        m = meta.get(code) or {}
        active = str(m.get("fund_status") or "active") == "active"
        cls[code] = nc.classify(hist.get(code) or [], asof, active=active,
                                estab=m.get("estab_date"),
                                first_seen=m.get("first_seen_date"), **kw)
    stamp = datetime.now(db.CN).isoformat(timespec="seconds")
    by_state: dict[str, int] = {}
    by_class: dict[str, int] = {}
    by_evidence: dict[str, int] = {}
    recheck_due = 0
    counted: dict[tuple[str, str], int] = {}
    for r in rows:
        code, gd = str(r["fcode"]), str(r["gap_date"])
        c = cls.get(code) or {"schedule_class": nc.UNKNOWN_SCHEDULE,
                              "last_nav_date": None, "median_gap_natural": None,
                              "reason": "insufficient_history"}
        exp = nc.expected_next(c.get("schedule_class"), c.get("last_nav_date"),
                               c.get("median_gap_natural"), c.get("cadence_weekday"))
        state = nc.gap_state(c.get("schedule_class"), gd, c.get("last_nav_date"),
                             exp, asof, c.get("median_gap_natural"),
                             c.get("cadence_weekday"), c.get("reason"),
                             hist.get(code) or [])
        by_state[state] = by_state.get(state, 0) + 1
        klass = c.get("schedule_class") or nc.UNKNOWN_SCHEDULE
        by_class[klass] = by_class.get(klass, 0) + 1
        counted[(klass, state)] = counted.get((klass, state), 0) + 1
        level, ev_code, next_check = _gap_evidence(
            klass, state, c.get("reason"), c.get("cadence_weekday"), exp, asof)
        by_evidence[level] = by_evidence.get(level, 0) + 1
        if next_check <= asof:
            recheck_due += 1
        if has_state and has_evidence:
            conn.execute(
                "UPDATE nav_gap_queue SET schedule_class=?, gap_state=?, state_reason=?,"
                " state_checked_at=?, evidence_level=?, recheck_reason=?,"
                " next_check_at=? WHERE fcode=? AND gap_date=?"
                " AND resolved_at IS NULL",
                (klass, state, c.get("reason"), stamp, level, ev_code,
                 next_check, code, gd))
        elif has_state:
            conn.execute(
                "UPDATE nav_gap_queue SET schedule_class=?, gap_state=?, state_reason=?,"
                " state_checked_at=? WHERE fcode=? AND gap_date=?"
                " AND resolved_at IS NULL",
                (klass, state, c.get("reason"), stamp, code, gd))
    if has_state:
        conn.commit()
    return {"as_of": asof, "checked": len(rows),
            "updated": len(rows) if has_state else 0,
            "by_state": by_state, "by_class": by_class,
            "by_evidence": by_evidence, "recheck_due": recheck_due,
            "by_class_state": [{"schedule_class": k[0], "state": k[1], "n": v}
                               for k, v in sorted(counted.items())]}


def _gap_rank_key(row: dict[str, Any], now: datetime) -> tuple:
    """有效优先级：原始优先级 − 等待加权（越等越靠前），再按缺口日、次数、代码。

    这块专门治"某类缺口永远排不进来"：只用 ORDER BY priority 时，当天缺口(1/5)
    一旦填满窗口，历史缺口(20) 一条都进不来（生产 1,486 条 attempts 全 0）。
    """
    try:
        base = int(row.get("priority") or 100)
    except (TypeError, ValueError):
        base = 100
    bonus = 0
    seen = row.get("first_seen_at")
    if seen:
        try:
            waited = (now - datetime.fromisoformat(str(seen))).days
            bonus = min(GAP_AGING_MAX_BONUS, max(0, waited // GAP_AGING_DAYS))
        except (TypeError, ValueError):
            bonus = 0
    return (base - bonus, str(row.get("gap_date") or ""),
            int(row.get("attempts") or 0), str(row.get("fcode") or ""))


def plan_gaps(conn, limit: int = 200, *, now: datetime | None = None,
              shares: dict[str, float] | None = None,
              include_never: bool = True) -> dict[str, Any]:
    """按"分类配额 + 等待加权"挑本轮要回补的缺口，返回可审计的分配明细。"""
    now = now or datetime.now(db.CN)
    stamp = now.isoformat(timespec="seconds")
    limit = max(1, int(limit))
    cols = ("fcode, gap_date, attempts, reason, priority, next_attempt_at,"
            " first_seen_at")
    has_state = _has_gap_state(conn)
    if has_state:
        cols += ", schedule_class, gap_state"
    if _has_gap_evidence(conn):
        cols += ", evidence_level, next_check_at"
    rows = [dict(r) for r in conn.execute(
        "SELECT %s FROM nav_gap_queue WHERE resolved_at IS NULL"
        " AND gave_up_at IS NULL AND (next_attempt_at IS NULL OR next_attempt_at <= ?)"
        % cols, (stamp,))]
    skipped: dict[str, int] = {}
    eligible: list[dict[str, Any]] = []
    for r in rows:
        state = r.get("gap_state")
        if state in GAP_SKIP_STATES:
            # suspected 的 not_expected 到期后放回复核队列（低优先、按分类配额），
            # 避免"推断为非披露日"变成永久排除；confirmed 的仍然只统计不消费。
            recheck = (state == "not_expected"
                       and r.get("evidence_level") == "suspected"
                       and r.get("next_check_at")
                       and str(r.get("next_check_at")) <= stamp)
            if not recheck:
                skipped[state] = skipped.get(state, 0) + 1
                continue
        if not include_never and r.get("reason") == "never_nav":
            continue
        eligible.append(r)
    share = dict(GAP_SHARES_DEFAULT)
    if shares:
        share.update({k: float(v) for k, v in shares.items()})
    buckets: dict[str, list[dict[str, Any]]] = {}
    for r in eligible:
        buckets.setdefault(str(r.get("reason") or "unknown"), []).append(r)
    for lst in buckets.values():
        lst.sort(key=lambda r: _gap_rank_key(r, now))
    quota = {k: int(round(limit * float(share.get(k, 0.0)))) for k in buckets}
    picked: list[dict[str, Any]] = []
    used: dict[str, int] = {k: 0 for k in buckets}
    taken: set[tuple[str, str]] = set()
    for reason, q in quota.items():
        for r in buckets[reason]:
            if used[reason] >= q or len(picked) >= limit:
                break
            key = (str(r["fcode"]), str(r["gap_date"]))
            if key in taken:
                continue
            picked.append(r)
            taken.add(key)
            used[reason] += 1
    if len(picked) < limit:
        rest = [r for bucket in buckets.values() for r in bucket
                if (str(r["fcode"]), str(r["gap_date"])) not in taken]
        rest.sort(key=lambda r: _gap_rank_key(r, now))
        for r in rest[:limit - len(picked)]:
            picked.append(r)
            taken.add((str(r["fcode"]), str(r["gap_date"])))
            used[str(r.get("reason") or "unknown")] = used.get(
                str(r.get("reason") or "unknown"), 0) + 1
    return {"limit": limit, "eligible": len(eligible), "picked": picked,
            "quota": quota, "used": used, "skipped_states": skipped,
            "by_reason_open": {k: len(v) for k, v in buckets.items()}}


def take_gaps(conn, limit: int = 200, *, now: datetime | None = None,
              include_never: bool = True) -> list[dict[str, Any]]:
    """取本轮要回的缺口（分类配额 + 等待加权，跳过 not_due/not_expected）。"""
    plan = plan_gaps(conn, limit, now=now, include_never=include_never)
    return plan["picked"]


def has_nav(conn, fcode: str, gap_date: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM fund_nav_daily WHERE fcode=? AND nav_date=? AND unit_nav IS NOT NULL",
        (str(fcode), str(gap_date))).fetchone()
    return row is not None


def missing_codes_on(conn, gap_date: str, *, types=None, limit: int = 500) -> list[str]:
    """某交易日缺失净值、但前后都有净值的在册基金（= 真正的单日缺口）。

    只要前后都有净值就说明基金没清盘、也没停牌式长期无数据，缺的只是那一天。
    清盘/合并基金由 freshness._active_clause 排除，不会把历史缺口灌进队列。
    """
    clause, params = fundtypes.where(types, column="f.type_group")
    active = freshness._active_clause(conn)
    sql = (
        "SELECT f.fcode FROM fund f WHERE " + clause + active +
        " AND EXISTS(SELECT 1 FROM fund_nav_daily a WHERE a.fcode=f.fcode"
        " AND a.nav_date<? AND a.unit_nav IS NOT NULL)"
        " AND EXISTS(SELECT 1 FROM fund_nav_daily b WHERE b.fcode=f.fcode"
        " AND b.nav_date>? AND b.unit_nav IS NOT NULL)"
        " AND NOT EXISTS(SELECT 1 FROM fund_nav_daily c WHERE c.fcode=f.fcode"
        " AND c.nav_date=? AND c.unit_nav IS NOT NULL)"
        " ORDER BY f.fcode LIMIT ?")
    return [r[0] for r in conn.execute(sql, (*params, gap_date, gap_date, gap_date,
                                             max(1, int(limit))))]


def sync_gaps(conn, gaps, *, types=None, limit: int = 500,
              now: datetime | None = None) -> int:
    """把 missing_nav_dates 报出的缺口日展开成 (基金, 交易日) 入队。

    gaps 是 collect.missing_nav_dates 的返回（[{"date": ..., "covered": ...}]）。
    只入队"前后都有净值"的单日缺口，避免把长期无数据的老基金灌进来。
    """
    added = 0
    budget = max(1, int(limit))
    for item in gaps or []:
        gap_date = str(item.get("date") or "")[:10]
        if not gap_date:
            continue
        codes = missing_codes_on(conn, gap_date, types=types, limit=budget)
        added += enqueue_gaps(conn, ((code, gap_date) for code in codes), now=now)
        budget = max(1, budget - len(codes))
    return added


def _base_pass_codes(conn, limit: int = 5000) -> set[str]:
    """最近一次成功筛选的 base_pass：这些基金的缺口直接影响榜单，优先回补。"""
    try:
        run = conn.execute(
            "SELECT run_id FROM screen_run WHERE status IN ('success','done')"
            " ORDER BY created_at DESC LIMIT 1").fetchone()
        if not run:
            return set()
        return {r[0] for r in conn.execute(
            "SELECT fcode FROM screen_run_input WHERE run_id=? AND passed=1 LIMIT ?",
            (run["run_id"], max(1, int(limit))))}
    except Exception:                                     # noqa: BLE001 - 旧库没有该表
        return set()


def discover_gaps(conn, cfg, business_date: str, *, as_of: str | None = None,
                  types=None, limit: int = 500, pools: dict[str, Any] | None = None,
                  context_id: str | None = None, lookback_days: int = 5,
                  now: datetime | None = None) -> dict[str, Any]:
    """按基金逐个发现缺口，覆盖旧实现的三个盲区（F-06）。

    旧逻辑只在"整交易日覆盖 < 50%"时才发现缺口，且要求基金前后都有净值：
      1) 缺 30 只但整日覆盖 96% → 一天都不入队；
      2) 新基金（后面还没净值）→ 永远不入队；
      3) 从没净值的基金 → 既不进分母也不入队，静默消失。

    现在三类一起扫：
      missing_on_as_of  应披露池里 as_of 当天没有净值的基金（优先级 1/5）
      historical_gap    最近 lookback 个交易日里某天缺、但之后有净值（20）
      never_nav         no_nav_never / unknown_lifecycle，从没净值（50）
    """
    from . import universe as universe_mod

    now = now or datetime.now(db.CN)
    as_of = str(as_of or business_date)[:10]
    pools = pools or universe_mod.build_pools(conn, cfg, business_date, types)
    pool_codes = [m["fcode"] for m in pools["members"] if m["included"]]
    never_codes = [m["fcode"] for m in pools["members"]
                   if m["reason"] in ("no_nav_never", "unknown_lifecycle")
                   and not m.get("last_nav_date")]
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS _gap_pool(fcode TEXT PRIMARY KEY)")
    conn.execute("DELETE FROM _gap_pool")
    conn.executemany("INSERT OR REPLACE INTO _gap_pool(fcode) VALUES(?)",
                     [(c,) for c in pool_codes])
    has_unit = any(r[1] == "unit_nav" for r in conn.execute(
        "PRAGMA table_info(fund_nav_daily)"))

    def unit_of(alias: str) -> str:
        return " AND %s.unit_nav IS NOT NULL" % alias if has_unit else ""

    unit = unit_of("n")
    base_pass = _base_pass_codes(conn)

    def missing_on(day: str) -> list[str]:
        return [r[0] for r in conn.execute(
            "SELECT s.fcode FROM _gap_pool s WHERE NOT EXISTS("
            " SELECT 1 FROM fund_nav_daily n WHERE n.fcode=s.fcode"
            " AND n.nav_date=?" + unit + ") ORDER BY s.fcode LIMIT ?",
            (day, max(1, int(limit))))]

    out = {"as_of": as_of, "business_date": business_date,
           "missing_on_as_of": 0, "historical_gap": 0, "never_nav": 0,
           "enqueued": 0, "skipped_over_limit": False}
    today_missing = missing_on(as_of)
    hot = [c for c in today_missing if c in base_pass]
    cold = [c for c in today_missing if c not in base_pass]
    added = enqueue_gaps(conn, ((c, as_of) for c in hot), now=now,
                         reason="missing_on_as_of", priority=1, context_id=context_id)
    added += enqueue_gaps(conn, ((c, as_of) for c in cold), now=now,
                          reason="missing_on_as_of", priority=5, context_id=context_id)
    out["missing_on_as_of"] = len(today_missing)
    out["enqueued"] += added
    out["skipped_over_limit"] = len(today_missing) >= int(limit)

    # 历史单日缺口：只回看最近几个交易日，且只取"之后有净值"的基金（说明它活着）。
    end_d = db.parse_ts(as_of)
    if end_d is not None:
        day = end_d.date() - timedelta(days=1)
        checked = 0
        while checked < max(1, int(lookback_days)) and (end_d.date() - day).days <= 21:
            if day.weekday() < 5:
                # 前后都要有净值才算"单日缺口"：只有后面有净值的是新基金首次披露，
                # 只有前面有净值的是清盘/停更，两类都不能当历史缺口灌进队列。
                codes = [r[0] for r in conn.execute(
                    "SELECT s.fcode FROM _gap_pool s WHERE NOT EXISTS("
                    " SELECT 1 FROM fund_nav_daily n WHERE n.fcode=s.fcode"
                    " AND n.nav_date=?" + unit + ") AND EXISTS("
                    " SELECT 1 FROM fund_nav_daily n2 WHERE n2.fcode=s.fcode"
                    " AND n2.nav_date>?" + unit_of("n2") + ") AND EXISTS("
                    " SELECT 1 FROM fund_nav_daily n3 WHERE n3.fcode=s.fcode"
                    " AND n3.nav_date<?" + unit_of("n3") + ") ORDER BY s.fcode LIMIT ?",
                    (day.isoformat(), day.isoformat(), day.isoformat(),
                     max(1, int(limit))))]
                if codes:
                    added = enqueue_gaps(conn, ((c, day.isoformat()) for c in codes),
                                         now=now, reason="historical_gap", priority=20,
                                         context_id=context_id)
                    out["historical_gap"] += len(codes)
                    out["enqueued"] += added
                checked += 1
            day -= timedelta(days=1)

    if never_codes:
        added = enqueue_gaps(conn, ((c, business_date) for c in never_codes[:max(1, int(limit))]),
                             now=now, reason="never_nav", priority=50,
                             context_id=context_id)
        out["never_nav"] = len(never_codes)
        out["enqueued"] += added
    return out


def consume_gaps(conn, fetch_one, *, limit: int = 200, max_attempts: int = 5,
                 now: datetime | None = None, backoff_base_min: int = 60,
                 backoff_max_min: int = 24 * 60) -> dict[str, Any]:
    """按队列顺序重试缺口：fetch_one(fcode) 由调用方注入（通常是 pzd 单只抓取）。

    判定以库内事实为准：抓取成功但该日仍无 unit_nav，就不算解决，继续留在
    队列里并累加 attempts；到 max_attempts 后不再取用（记录保留给健康页）。
    """
    now = now or datetime.now(db.CN)
    plan = plan_gaps(conn, limit, now=now)
    rows = [r for r in plan["picked"] if int(r["attempts"] or 0) < max_attempts]
    stats = {"attempted": 0, "resolved": 0, "still_missing": 0, "fetch_failed": 0,
             "gave_up": 0, "by_reason": {},
             "plan": {"limit": plan["limit"], "eligible": plan["eligible"],
                      "quota": plan["quota"], "used": plan["used"],
                      "skipped_states": plan["skipped_states"],
                      "open_by_reason": plan["by_reason_open"]}}
    for row in rows:
        fcode, gap_date = row["fcode"], row["gap_date"]
        stats["attempted"] += 1
        try:
            res = fetch_one(fcode) or {}
            ok = bool(res.get("ok"))
        except Exception:                                     # noqa: BLE001
            ok = False
        reason = str(row.get("reason") or "single_day")
        stats["by_reason"][reason] = stats["by_reason"].get(reason, 0) + 1
        if not ok:
            stats["fetch_failed"] += 1
            mark_gap(conn, fcode, gap_date, "fetch_failed", now=now,
                     max_attempts=max_attempts, backoff_base_min=backoff_base_min,
                     backoff_max_min=backoff_max_min)
            continue
        if has_nav(conn, fcode, gap_date):
            stats["resolved"] += 1
            mark_gap(conn, fcode, gap_date, "ok", resolved=True, now=now)
        else:
            stats["still_missing"] += 1
            mark_gap(conn, fcode, gap_date, "still_missing", now=now,
                     max_attempts=max_attempts, backoff_base_min=backoff_base_min,
                     backoff_max_min=backoff_max_min)
    stats["gave_up"] = int(conn.execute(
        "SELECT COUNT(*) FROM nav_gap_queue WHERE resolved_at IS NULL"
        " AND (gave_up_at IS NOT NULL OR attempts>=?)",
        (max_attempts,)).fetchone()[0] or 0)
    return stats

# ── 3. 日更健康快照 ─────────────────────────────────────────
def _last_weekday(today: date) -> date:
    """上一工作日（不含今天）。中国节假日不建模，只做粗粒度滞后判据。"""
    day = today - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def _run_block(conn, now: datetime, minutes: int, cfg=None) -> dict[str, Any]:
    from . import health as health_mod

    max_minutes = DEFAULT_MAX_RUN_MINUTES
    if cfg is not None:
        try:
            max_minutes = int(cfg.get("ops", "max_run_minutes",
                                      default=DEFAULT_MAX_RUN_MINUTES) or 0)
        except Exception:                         # noqa: BLE001 - 配置坏了不许拖垮健康页
            max_minutes = DEFAULT_MAX_RUN_MINUTES
    # F-111：这是"日更健康"快照，最近一轮必须取 daily，才能与 technical 块
    # 的判据对齐；旧实现取全表最近一行，一次 fuse/screen 轮次就能把 daily 的
    # 结论盖掉，于是 checks.run 与 technical.last_run_outcome 各说各话。
    last = conn.execute(
        "SELECT run_id, mode, status, started_at, finished_at, notes, abandon_reason"
        " FROM run WHERE mode='daily' ORDER BY started_at DESC LIMIT 1").fetchone()
    if last is None:
        last = conn.execute(
            "SELECT run_id, mode, status, started_at, finished_at, notes, abandon_reason"
            " FROM run ORDER BY started_at DESC LIMIT 1").fetchone()
    running = [dict(r) for r in conn.execute(
        "SELECT run_id, mode, started_at, heartbeat_at FROM run"
        " WHERE status='running' ORDER BY started_at")]
    for item in running:
        beat = db.parse_ts(item.get("heartbeat_at") or item.get("started_at"))
        item["silent_minutes"] = (round((now - beat).total_seconds() / 60.0, 1)
                                  if beat else None)
        started = db.parse_ts(item.get("started_at"))
        item["elapsed_minutes"] = (round((now - started).total_seconds() / 60.0, 1)
                                   if started else None)
        if max_minutes and (item["elapsed_minutes"] or 0) > max_minutes:
            item["overrun"] = True
    abandoned_7d = conn.execute(
        "SELECT COUNT(*) FROM run WHERE status='abandoned' AND finished_at >= ?",
        ((now - timedelta(days=7)).isoformat(timespec="seconds"),)).fetchone()[0]
    data: dict[str, Any] = {
        "last": dict(last) if last else None,
        "running": running,
        "abandoned_7d": int(abandoned_7d or 0),
        "stale": stale_runs(conn, minutes, now=now),
    }
    if not last:
        data["status"] = "fail"
        data["detail"] = "run 表为空：从未成功跑过日更"
        return data
    age_h = None
    finished = db.parse_ts(last["finished_at"] or last["started_at"])
    if finished:
        age_h = round((now - finished).total_seconds() / 3600.0, 2)
    data["age_hours"] = age_h
    # F-111：受控跳过 / 门禁拦截 / 进行中 / 并发占用必须与技术失败分开。
    # 旧实现直接读原始 status，把 failed+no_effective_nav_date（采集已完成、被发布
    # 资格门禁拦下）判成 fail；同一个 run 在 technical 块里走 classify 却是
    # controlled_skip —— 一份快照给出两个相反结论，503 只看前者。
    outcome = health_mod.from_run_row(last)
    verdict = outcome.get("outcome")
    data["outcome"] = outcome
    data["raw_status"] = last["status"]
    data["max_run_minutes"] = max_minutes
    longest = max([r.get("elapsed_minutes") or 0 for r in running] or [0])
    overrun = [r for r in running if r.get("overrun")]
    if verdict == health_mod.FAILED:
        data["status"] = "fail"
        data["detail"] = "最近一次日更为技术异常（原始状态 %s，%s）" % (
            last["status"], outcome.get("reason") or "无原因码")
        if last["status"] == "abandoned":
            data["detail"] = "最近一次日更被看门狗回收（%s），按技术异常处理" % (
                last["abandon_reason"] or "无原因码")
    elif data["stale"]:
        data["status"] = "warn"
        data["detail"] = "%d 个 run 心跳超时未回收" % len(data["stale"])
    elif overrun:
        # 心跳还在刷但墙钟已经很久：僵尸与"单阶段跑了几小时"都属异常，不能报 ok。
        data["status"] = ("fail" if max_minutes and longest > 2 * max_minutes else "warn")
        data["detail"] = "有 %d 个 run 已运行 %.0f 分钟（上限 %d 分钟）" % (
            len(overrun), longest, max_minutes)
    elif verdict == health_mod.CONTROLLED_SKIP:
        data["status"] = "ok"
        data["detail"] = "最近一次日更为%s（%s）" % (
            outcome.get("label"), outcome.get("reason") or "无原因码")
    elif verdict == health_mod.BUSY:
        data["status"] = "warn"
        data["detail"] = "最近一次日更为并发占用（%s）" % (outcome.get("reason") or "lock_held")
    elif verdict == health_mod.PENDING:
        data["status"] = "ok"
        data["detail"] = "最近一次日更仍在进行（已 %.0f 分钟，上限 %d 分钟）" % (
            longest, max_minutes)
    else:
        data["status"] = "ok"
        data["detail"] = "最近一次日更 %s" % (last["status"])
    return data



def _pool_drift(conn, ctx, scope: dict) -> dict:
    """F-100：发布时冻结的成员名单 vs 现在重算的成员名单。

    universe_scope_v2 在 build 上下文时逐只落库（included/reason），这才是
    发布当时的权威名单；健康页原来只比两个百分数，24 只成员漂移（0.26pp）
    被 0.5pp 容差吞掉。现在逐只列出进出，并带上各自的原因码。
    """
    out = {"basis": "no_context", "frozen": None,
           "current": scope.get("should_disclose_size"),
           "added": [], "removed": [], "added_n": 0, "removed_n": 0,
           "reason_counts": {}}
    ctx_id = (ctx or {}).get("context_id")
    if not ctx_id:
        return out
    try:
        rows = conn.execute(
            "SELECT fcode, included, reason FROM universe_scope_v2 WHERE context_id=?",
            (ctx_id,)).fetchall()
    except Exception:                             # noqa: BLE001 - 老库无该表
        out["basis"] = "scope_table_missing"
        return out
    if not rows:
        out["basis"] = "frozen_members_missing"
        return out
    frozen = {r["fcode"] for r in rows if r["included"]}
    current = set(scope.get("included") or [])
    cur_reason = {m.get("fcode"): m.get("reason") for m in (scope.get("members") or [])}
    added = sorted(current - frozen)
    removed = sorted(frozen - current)
    counts = {}
    for code in added:
        key = "added:%s" % (cur_reason.get(code) or "included")
        counts[key] = counts.get(key, 0) + 1
    for code in removed:
        key = "removed:%s" % (cur_reason.get(code) or "excluded")
        counts[key] = counts.get(key, 0) + 1
    out.update(basis="universe_scope_v2", frozen=len(frozen), added=added,
               removed=removed, added_n=len(added), removed_n=len(removed),
               reason_counts=counts)
    return out

def _nav_block(conn, cfg, now: datetime) -> dict[str, Any]:
    """净值健康：三口径同时给出，主口径 = 应披露池（F-04 / F-16）。

    历史教训有两条，方向相反，所以这里必须同时保留"发布口径"和"重算口径"：
    1) 只读 run_context 时，一旦发布停摆，健康页跟着一起瞎；
    2) 只用 fund 全表重算时，新入库的无净值基金把 12-07 从 94.0% 压到 88.5%，
       健康页长期报"落后 3 天"，而当时 run_context 里已发布的就是 12-07。

    现在：主口径取 run_context 冻结值（没有则重算），另给应披露/筛选/监控三个
    池的规模与覆盖、新基金补全率、未知生命周期只数；两个口径差异过大直接报冲突。
    """
    from . import universe as universe_mod

    types = cfg.get("universe", "types") or None
    ctx = runcontext.latest_published(conn) or runcontext.latest(conn)
    # 没有运行快照时按"库里最新的净值日"评估，取不到再退上一工作日。
    # 用 now.date() 会让周一永远差一天；用"昨天"又会在当天数据已入库时错判。
    business_date = (ctx or {}).get("business_date")
    if not business_date:
        try:
            business_date = conn.execute(
                "SELECT MAX(nav_date) FROM fund_nav_daily").fetchone()[0]
        except Exception:                        # noqa: BLE001 - 空库/缺表
            business_date = None
    business_date = str(business_date or _last_weekday(now.date()).isoformat())[:10]
    try:
        # 池只算一次：coverage_report 接受 pools 入参，健康页再用同一份算成员漂移，
        # 免得同一请求里两套分母（F-100 的一半根因就是两处各算一套）。
        scope = universe_mod.build_pools(conn, cfg, business_date, types)
        report = universe_mod.coverage_report(conn, cfg, business_date, types,
                                              pools=scope)
    except Exception as exc:                      # noqa: BLE001 - 健康页不能因口径异常 500
        return {"status": "unknown", "detail": "净值覆盖率计算失败: %s" % exc}
    expected = _last_weekday(now.date())
    frozen_eff = (ctx or {}).get("nav_as_of")
    eff = frozen_eff or report["should_disclose"]["effective_date"]
    lag = None
    if eff:
        try:
            lag = (expected - date.fromisoformat(str(eff)[:10])).days
        except ValueError:
            lag = None
    warn_days = cfg.get("ops", "nav_lag_warn_days", default=DEFAULT_NAV_LAG_WARN_DAYS)
    sd = report["should_disclose"]
    status = "ok"
    detail = "有效净值日 %s" % (eff or "缺失")
    if not eff:
        status, detail = "fail", "没有任何日期达到覆盖率门槛"
    elif lag is not None and lag > int(warn_days):
        status = "warn"
        detail = "有效净值日 %s 落后上一工作日 %d 天" % (eff, lag)
    # §十一：连续无新有效净值日是"数据停了"的强信号，超过 fail 阈值必须冒头，
    # 不能靠日常 warn 混在噪音里——那正是第四阶段停摆 4 天没人发现的原因。
    fail_days = cfg.get("ops", "nav_stale_fail_days", default=DEFAULT_NAV_STALE_FAIL_DAYS)
    if lag is not None and fail_days and lag >= int(fail_days):
        status = "fail"
        detail = "有效净值日 %s 已连续 %d 天未前进（阈值 %d 天）" % (eff, lag, int(fail_days))
    cov_pct = sd.get("coverage_pct")
    detail += "（池口径 %d 只，覆盖 %s%%；筛选池 %d 只；未知生命周期 %d 只）" % (
        sd.get("size") or 0, "%.2f" % cov_pct if cov_pct is not None else "-",
        report["screening"]["size"], report["excluded"]["unknown_lifecycle"])
    conflicts = list(report.get("conflicts") or [])
    # F-100：发布口径与当前候选口径必须**同时**出现在健康页，且成员漂移要逐只可见。
    # 旧实现只在两个百分数差 > 0.5pp 时才记冲突，24 只成员进出（0.26pp）被容差吞掉，
    # 于是"发布用的池"和"现在重算的池"长期对不上而没人看见。
    drift = _pool_drift(conn, ctx, scope)
    pub_pct = (float(ctx["coverage_pct"])
               if ctx and ctx.get("coverage_pct") is not None else None)
    delta_pp = (round(pub_pct - float(cov_pct), 4)
                if pub_pct is not None and cov_pct is not None else None)
    drift_n = int(drift.get("added_n") or 0) + int(drift.get("removed_n") or 0)
    drift_warn = int(cfg.get("ops", "member_drift_warn", default=50) or 50)
    if ctx and pub_pct is not None and cov_pct is not None \
            and (drift_n or abs(pub_pct - float(cov_pct)) > 0.05):
        conflicts.append(
            "published_vs_current_candidate: 发布口径 %.2f%%（分母 %s）vs 当前候选"
            " %.2f%%（分母 %s）；成员漂移 +%d/-%d（逐只见 coverage.drift）"
            % (pub_pct, ctx.get("universe_size"), float(cov_pct), sd.get("size"),
               int(drift.get("added_n") or 0), int(drift.get("removed_n") or 0)))
    # 成员漂移或百分数差超过阈值才升级状态：口径差异本身是要展示的信息，
    # 但差得离谱（或成员大批进出）必须冒头，不能只写在 conflicts 里。
    if drift_n >= drift_warn and status == "ok":
        status = "warn"
        detail += "；成员漂移 %d 只（阈值 %d）" % (drift_n, drift_warn)
    delta_warn = float(cfg.get("ops", "coverage_delta_warn_pp", default=1.0) or 1.0)
    if delta_pp is not None and abs(delta_pp) >= delta_warn and status == "ok":
        status = "warn"
        detail += "；发布与重算口径差 %.2fpp（阈值 %.2f）" % (delta_pp, delta_warn)
    if conflicts and status == "ok":
        detail += "；口径冲突 %d 项" % len(conflicts)
    backfill = report["new_funds"]
    return {
        "status": status,
        "detail": detail,
        "effective_date": eff,
        "source": "run_context" if ctx else "fund_table",
        "universe": sd.get("size"),
        # 顶层 effective_* 是"发布口径"：有快照就用快照冻结值，别让重算值盖掉它。
        "effective_coverage_pct": (float(ctx["coverage_pct"])
                                   if ctx and ctx.get("coverage_pct") is not None
                                   else cov_pct),
        "max_date": (sd.get("by_date") or [{}])[0].get("date") if sd.get("by_date") else None,
        "business_date": (ctx or {}).get("business_date") or business_date,
        "metric_as_of": (ctx or {}).get("metric_as_of"),
        "expected_business_date": expected.isoformat(),
        "lag_days": lag,
        "min_coverage_pct": report["min_coverage_pct"],
        "pools": {
            "should_disclose": {"size": sd.get("size"), "covered": sd.get("covered"),
                                "coverage_pct": cov_pct,
                                "effective_date": sd.get("effective_date")},
            "screening": report["screening"],
            "monitor": report["monitor"],
        },
        "excluded": report["excluded"],
        "new_funds": backfill,
        "coverage": {
            "published": {
                "basis": "frozen_context",
                "coverage_pct": pub_pct,
                "universe": (ctx or {}).get("universe_size"),
                "business_date": (ctx or {}).get("business_date"),
                "nav_as_of": (ctx or {}).get("nav_as_of"),
                "evidence_id": (ctx or {}).get("coverage_evidence_id"),
            },
            "current_candidate": {
                "basis": "recomputed_at_business_date",
                "coverage_pct": cov_pct,
                "universe": sd.get("size"),
                "covered": sd.get("covered"),
                "business_date": business_date,
            },
            "delta_pp": delta_pp,
            "drift": drift,
        },
        "conflicts": conflicts,
        "by_date": (sd.get("by_date") or [])[:7],
        "recomputed": {
            "effective_date": sd.get("effective_date"),
            "effective_coverage_pct": cov_pct,
            "universe": sd.get("size"),
        },
    }


def _stamp(value):
    """时间戳归一化：容器调度器写 epoch 秒（float），库内写 ISO 串，两种都要认。

    db.parse_ts 只吃 ISO 串；直接拿 epoch 去 fromisoformat 会静默返回 None，
    健康页于是长期报「心跳缺时间戳」——正是这个坑。
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), db.CN)
        except (OverflowError, OSError, ValueError):
            return None
    return db.parse_ts(value)


def _publish_block(conn, effective_nav_date: str | None = None,
                   cfg: Config | None = None, now: datetime | None = None) -> dict[str, Any]:
    """发布面健康：有没有发布、发布的东西是不是当前数据、门禁怎么说。

    门禁 warning 是发布时就被接受并记录的已知缺口，不是事故——常驻 warn 会把
    真正的失败淹没掉，所以 warning 只记进 gate_status，不改总状态。
    """
    pub = conn.execute(
        "SELECT publication_id, run_id, generation, created_at, status, nav_as_of"
        " FROM publication ORDER BY created_at DESC LIMIT 1").fetchone()
    gate = conn.execute(
        "SELECT publication_id, run_id, status, created_at, blocks_json, warnings_json"
        " FROM publication_gate ORDER BY created_at DESC LIMIT 1").fetchone()
    gate_status = gate["status"] if gate else None

    def _codes(raw) -> list[str]:
        try:
            val = json.loads(raw or "[]")
        except (TypeError, ValueError):
            return []
        if isinstance(val, dict):
            val = val.get("codes") or []
        return [str(v.get("code") if isinstance(v, dict) else v) for v in (val or [])]

    gate_blocks = _codes(gate["blocks_json"]) if gate else []
    gate_warnings = _codes(gate["warnings_json"]) if gate else []
    if not pub:
        return {"status": "fail", "detail": "从未发布过报告", "publication": None,
                "gate": dict(gate) if gate else None, "gate_status": gate_status}
    status = "ok"
    detail = "最近发布 %s" % pub["created_at"]
    pub_nav = str(pub["nav_as_of"] or "")[:10] or None
    # §十一：长期没有新的成功发布 = 发布链路停了。生产 12-04→12-08 就停过 4 天，
    # 当时健康页只显示"最近发布 12-04"，没有任何一处变红。
    stale_days = None
    created = pub["created_at"]
    if created:
        try:
            stale_days = ((now or datetime.now(db.CN)).date()
                          - datetime.fromisoformat(str(created)).date()).days
        except ValueError:
            stale_days = None
    max_silent = cfg.get("ops", "publish_stale_fail_days", default=DEFAULT_PUBLISH_STALE_FAIL_DAYS)
    if gate and gate["status"] == "blocked":
        status, detail = "fail", "最近一次发布尝试被门禁 blocked（%s）" % gate["created_at"]
    elif pub_nav and effective_nav_date and pub_nav < str(effective_nav_date)[:10]:
        lag = (date.fromisoformat(str(effective_nav_date)[:10])
               - date.fromisoformat(pub_nav)).days
        status = "warn"
        detail = "发布落后有效净值日：published nav_as_of=%s，库里已到 %s（差 %d 天）" % (
            pub_nav, str(effective_nav_date)[:10], lag)
    elif gate_status == "warning":
        detail = "最近发布 %s（门禁 warning，已记录）" % pub["created_at"]
    if status != "fail" and stale_days is not None and max_silent \
            and stale_days >= int(max_silent):
        status = "fail"
        detail = "已连续 %d 天没有新的成功发布（最近 %s，阈值 %d 天）" % (
            stale_days, pub["created_at"], int(max_silent))
    # F-111：blocking_count=0 的 warning 与"真的被拦下"必须在健康页分得清。
    gate_info = None
    if gate:
        gate_info = {k: gate[k] for k in ("publication_id", "run_id", "status", "created_at")}
        gate_info["blocking_count"] = len(gate_blocks)
        gate_info["warning_count"] = len(gate_warnings)
        gate_info["blocking_codes"] = gate_blocks[:10]
        gate_info["warning_codes"] = sorted(set(gate_warnings))[:10]
    return {"status": status, "detail": detail,
            "publication": dict(pub), "gate": gate_info,
            "gate_status": gate_status,
            "blocking_count": len(gate_blocks),
            "warning_count": len(gate_warnings),
            "warning_codes": sorted(set(gate_warnings))}


def heartbeat_path(cfg):
    state_dir = cfg.get("paths", "state_dir", default="var/state")
    return cfg.root / str(state_dir) / "scheduler-heartbeat.json"


def _scheduler_block(cfg, now: datetime, conn=None) -> dict[str, Any]:
    path = heartbeat_path(cfg)
    if not path.exists():
        return {"status": "unknown", "detail": "未找到调度器心跳文件（非容器调度模式？）",
                "path": str(path), "heartbeat": None}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"status": "warn", "detail": "调度器心跳不可读: %s" % exc,
                "path": str(path), "heartbeat": None}
    stamp = _stamp(data.get("updated_at") or data.get("last_run_at"))
    age_s = (now - stamp).total_seconds() if stamp else None
    max_age = int(cfg.get("ops", "heartbeat_max_age_s",
                          default=DEFAULT_HEARTBEAT_MAX_AGE_S) or 0)
    status, detail = "ok", "调度器心跳 %ss 前" % (round(age_s) if age_s is not None else "?")
    if age_s is None:
        status, detail = "warn", "心跳缺时间戳"
    elif max_age and age_s > max_age:
        status, detail = "fail", "调度器心跳已 %d 分钟未更新" % round(age_s / 60.0)
    else:
        # F-96：旧实现只看 last_exit 是否为 0，把"门禁正常拦截"的受控跳过
        # 一直报成故障。这里按分层判据分类：只有真正 failed 才算技术异常，
        # 受控跳过与并发占用只记事实，不改技术健康；历史 exit 值原样保留。
        from . import health as health_mod
        outcome = None
        if data.get("last_outcome"):
            outcome = health_mod.classify(data.get("last_status") or data.get("last_outcome"),
                                          reason=data.get("last_reason"),
                                          blocked_by=data.get("last_blocked_by"))
        elif conn is not None:
            row = conn.execute(
                "SELECT status, notes FROM run WHERE mode='daily'"
                " ORDER BY started_at DESC LIMIT 1").fetchone()
            if row is not None:
                outcome = health_mod.from_run_row(row)
        if outcome is None and data.get("last_exit") not in (None, 0):
            # 没有库内记录可核对（例如心跳来自一次性的 --once 容器）：只能记事实，
            # 不能凭一个退出码断言技术故障；真故障要由库内 run 状态证明。
            status = "warn"
            detail = "上一轮 daily 退出码 %s（无库内记录可核对）" % data.get("last_exit")
        if outcome is not None:
            data["last_outcome"] = outcome["outcome"]
            data["last_outcome_label"] = outcome["label"]
            if outcome["outcome"] == health_mod.FAILED:
                status = "fail"
                detail = "上一轮 daily 技术异常（exit=%s，%s）" % (
                    data.get("last_exit"), outcome.get("reason") or "无原因码")
            elif outcome["outcome"] == health_mod.CONTROLLED_SKIP:
                status = "ok"
                detail = "心跳 %ss 前；上一轮为%s（%s）" % (
                    round(age_s) if age_s is not None else "?",
                    outcome["label"], outcome.get("reason") or "无原因码")
    return {"status": status, "detail": detail, "path": str(path),
            "age_seconds": round(age_s, 1) if age_s is not None else None,
            "heartbeat": data}


def _stall_block(conn, now: datetime, *, warn_windows: int = 3) -> dict[str, Any]:
    """连续窗口停滞告警（Stage 6.7 §九）。

    "最近一次 skipped" 看不出停摆有多严重：12-09 21:30 failed、12-10 08:00
    skipped、12-10 12:44 skipped 连成一片时，健康页仍只写"最近一次日更 skipped"。
    这里按 run 表倒数，数出连续多少个日更窗口没有成功（含合法延后），
    并把每轮原因列出来，超过 warn_windows 直接 warn。
    """
    import re

    try:
        rows = conn.execute(
            "SELECT run_id, status, notes, started_at, finished_at FROM run"
            " WHERE mode='daily' ORDER BY started_at DESC LIMIT 20").fetchall()
    except Exception as exc:                      # noqa: BLE001 - 空库/缺表
        return {"status": "unknown", "detail": "读取 run 表失败：%s" % exc}

    def _reason(notes: str | None) -> str | None:
        text = notes or ""
        m = (re.search(r'"reason"\s*:\s*"([^"]+)"', text)
             or re.search(r"reason=([a-z_]+)", text))
        return m.group(1) if m else None

    from . import health as health_mod

    consecutive = 0
    reasons: list[str] = []
    pending: list[dict[str, Any]] = []
    last_success = None
    for row in rows:
        outcome = health_mod.from_run_row(row)
        verdict = outcome.get("outcome")
        if verdict == health_mod.SUCCESS:
            last_success = row["finished_at"] or row["started_at"]
            break
        if verdict in (health_mod.BUSY, health_mod.PENDING):
            # F-111：并发占用与"本轮还在跑"不是停滞，单列出来，也不切断连续计数
            # （旧实现把它们算成"没有成功"，于是 07:30 刚开跑几分钟就报警）。
            pending.append({"run_id": row["run_id"], "outcome": verdict,
                            "reason": _reason(row["notes"]) or str(row["status"])})
            continue
        consecutive += 1
        reasons.append(_reason(row["notes"]) or str(row["status"]))

    detail = "最近 %d 个日更窗口没有成功" % consecutive if consecutive else "最近一轮日更成功"
    if consecutive:
        detail += "（原因：%s）" % "、".join(reasons[:5])
    if pending:
        detail += "；另有 %d 轮进行中/并发占用（不计入停滞）" % len(pending)
    if last_success:
        detail += "；上次成功 %s" % last_success
    status = "warn" if consecutive >= int(warn_windows) else "ok"
    return {"status": status, "consecutive_windows": consecutive,
            "reasons": reasons[:5], "pending_windows": pending[:10],
            "pending_count": len(pending), "last_success_at": last_success,
            "warn_windows": int(warn_windows), "detail": detail}


def _technical_block(conn, cfg, now: datetime, minutes: int) -> dict[str, Any]:
    """技术健康：进程/心跳/调度时效/真实异常。判死理由必须能指向真故障。

    受控跳过（门禁拦截、无新有效日、等披露）与并发占用都不进这里；它们属于
    业务健康，见 _business_block。
    """
    from . import health as health_mod

    hb = _scheduler_block(cfg, now, conn)
    problems: list[str] = []
    hb_status = hb.get("status")
    if hb_status == "fail":
        problems.append(hb.get("detail") or "调度器心跳异常")
    elif hb_status == "unknown":
        problems.append(hb.get("detail") or "调度器心跳未知")
    last = conn.execute(
        "SELECT run_id, status, started_at, finished_at, notes FROM run"
        " WHERE mode='daily' ORDER BY started_at DESC LIMIT 1").fetchone()
    outcome = health_mod.from_run_row(last) if last is not None else None
    if outcome and outcome["outcome"] == health_mod.FAILED:
        problems.append("最近一轮日更为技术异常（%s）" % (outcome.get("reason") or "无原因码"))
    silent = stale_runs(conn, minutes, now=now)
    if silent:
        problems.append("%d 个 run 心跳超时未回收" % len(silent))
    status = "fail" if problems else ("warn" if hb_status == "warn" else "ok")
    detail = "；".join(problems) if problems else "心跳、调度时效与最近一轮均正常"
    return {"status": status, "detail": detail, "problems": problems,
            "scheduler": hb, "last_run_outcome": outcome}


def _business_block(conn, cfg, now: datetime) -> dict[str, Any]:
    """业务健康：最近可信发布、目标日、真实阻断原因/连续窗口/陈旧程度。

    合法 skip 不是发布成功，也不清除陈旧告警：连续窗口数与"最近一次成功发布
    距今几天"同时给出，谁看都说得清"数据没到"与"链路坏了"的区别。
    """
    from . import health as health_mod

    rows = conn.execute(
        "SELECT run_id, mode, status, notes, started_at, finished_at FROM run"
        " WHERE mode='daily' ORDER BY started_at DESC LIMIT 20").fetchall()
    consecutive = 0
    windows: list[dict[str, Any]] = []
    last_success_at = None
    for row in rows:
        item = health_mod.from_run_row(row)
        if item["outcome"] == health_mod.SUCCESS:
            last_success_at = row["finished_at"] or row["started_at"]
            break
        if item["outcome"] in (health_mod.BUSY, health_mod.PENDING):
            # 并发占用与"本轮还在跑"都不算一个"被阻断的窗口"（同一窗口内会补上），
            # 但也不是成功，继续往前看。
            windows.append({"run_id": row["run_id"], "outcome": item["outcome"],
                            "reason": item.get("reason"), "at": row["started_at"]})
            continue
        consecutive += 1
        windows.append({"run_id": row["run_id"], "outcome": item["outcome"],
                        "reason": item.get("reason"),
                        "blocked_by": item.get("blocked_by") or [],
                        "at": row["started_at"]})

    pub = conn.execute(
        "SELECT publication_id, generation, created_at, nav_as_of FROM publication"
        " WHERE status='committed' ORDER BY created_at DESC LIMIT 1").fetchone()
    pub_nav = str(pub["nav_as_of"])[:10] if pub and pub["nav_as_of"] else None
    pub_at = str(pub["created_at"]) if pub and pub["created_at"] else None
    latest_nav = conn.execute("SELECT MAX(nav_date) FROM fund_nav_daily").fetchone()
    latest_nav = str(latest_nav[0])[:10] if latest_nav and latest_nav[0] else None

    lag_days = None
    lag_sessions = None
    if pub_nav:
        try:
            lag_days = (now.date() - date.fromisoformat(pub_nav)).days
        except ValueError:
            lag_days = None
        if latest_nav and latest_nav > pub_nav:
            try:
                lag_sessions = int(conn.execute(
                    "SELECT COUNT(DISTINCT nav_date) FROM fund_nav_daily"
                    " WHERE nav_date > ? AND nav_date <= ?",
                    (pub_nav, latest_nav)).fetchone()[0] or 0)
            except Exception:                     # noqa: BLE001 - 缺表按未知处理
                lag_sessions = None
        elif latest_nav:
            lag_sessions = 0

    reasons = [w.get("reason") for w in windows if w.get("reason")]
    blocked_by: list[str] = []
    for item in windows:
        for code in (item.get("blocked_by") or []):
            if code not in blocked_by:
                blocked_by.append(code)

    warn_windows = int(cfg.get("ops", "stall_warn_windows", default=3) or 3)
    stale_warn = int(cfg.get("ops", "publish_stale_warn_days", default=3) or 3)
    state = "ok"
    if windows and windows[0]["outcome"] == health_mod.FAILED:
        state = "anomaly"
    elif consecutive >= 1:
        state = "blocked"
    if lag_days is not None and lag_days >= stale_warn and state == "ok":
        state = "stale"
    elif lag_days is not None and lag_days >= stale_warn:
        state = "blocked" if state == "blocked" else "stale"

    parts = []
    if consecutive:
        parts.append("连续 %d 个日更窗口未产生新发布" % consecutive)
        if reasons:
            parts.append("原因：%s" % "、".join(dict.fromkeys(reasons[:4])))
    elif windows:
        parts.append("最近窗口为 %s" % windows[0]["outcome"])
    else:
        parts.append("没有日更记录")
    if pub_nav:
        parts.append("最近发布净值日 %s（%s 天前%s）" % (
            pub_nav, lag_days,
            "，落后 %d 个交易日" % lag_sessions if lag_sessions else ""))
    else:
        parts.append("从未发布")
    if last_success_at:
        parts.append("上次成功轮 %s" % last_success_at)
    return {
        "state": state,
        "detail": "；".join(parts),
        "consecutive_blocked_windows": consecutive,
        "warn_windows": warn_windows,
        "reasons": list(dict.fromkeys(reasons))[:6],
        "blocked_by": blocked_by[:6],
        "windows": windows[:6],
        "last_success_run_at": last_success_at,
        "publication": {"publication_id": pub["publication_id"] if pub else None,
                        "generation": pub["generation"] if pub else None,
                        "created_at": pub_at, "nav_as_of": pub_nav},
        "latest_nav_date": latest_nav,
        "published_lag_days": lag_days,
        "published_lag_sessions": lag_sessions,
        "stale_warn_days": stale_warn,
        "note": "受控跳过不是发布成功：连续窗口数与陈旧天数同时给出，不清零历史记录。",
    }


def snapshot(conn, cfg, *, now: datetime | None = None,
             reap_first: bool = False) -> dict[str, Any]:
    """日更健康总览。reap_first=True 时先回收僵尸 run 再出快照。"""
    now = now or datetime.now(db.CN)
    minutes = stale_minutes(cfg)
    reaped = reap(conn, minutes, now=now) if reap_first else []
    nav = _nav_block(conn, cfg, now)
    nav_eff = nav.get("effective_date")
    blocks = {
        "run": _run_block(conn, now, minutes, cfg),
        "nav": nav,
        "publish": _publish_block(conn, nav_eff, cfg, now),
        "scheduler": _scheduler_block(cfg, now, conn),
        "stall": _stall_block(conn, now,
                              warn_windows=cfg.get("ops", "stall_warn_windows", default=3)),
    }
    technical = _technical_block(conn, cfg, now, minutes)
    business = _business_block(conn, cfg, now)
    gap = gap_stats(conn, now=now)
    gap_status = "ok" if gap["open"] == 0 else "warn"
    blocks["gap"] = {"status": gap_status,
                     "detail": ("无未解决缺口" if gap["open"] == 0
                                else "%d 个缺口待回补（其中放弃重试 %d，仍计入未解决），"
                                     "最早 %s" % (gap["open"], gap["gave_up"],
                                                gap["oldest_gap_date"])),
                     **gap}
    # F-20：跨源独立校验的"有没有样本"必须单独可见。
    try:
        from .validate import cross as cross_mod
        blocks["cross_source"] = cross_mod.coverage_alarm(conn, cfg, days=7)
    except Exception as exc:                              # noqa: BLE001
        blocks["cross_source"] = {"status": "unknown", "detail": "跨源告警不可用：%s" % exc}

    # F-10：raw 原始证据缺失是"看起来成功但没有证据"，必须出现在健康页上，
    # 不能只在 fetch_log 里安静地留着。
    try:
        from .audit import raw_evidence
        st = raw_evidence.stats(conn)
        missing = int((st.get("by_state") or {}).get("missing") or 0)
        blocks["raw_evidence"] = {
            "status": "ok" if missing == 0 else "warn",
            "detail": ("原始响应证据齐全" if missing == 0
                       else "%d 条原始响应缺失（已重取 %d / 失败 %d）"
                            % (missing, st.get("refetch_ok") or 0, st.get("refetch_failed") or 0)),
            **st,
        }
    except Exception as exc:                              # noqa: BLE001 - 巡检失败不拖垮健康页
        blocks["raw_evidence"] = {"status": "unknown", "detail": "raw 巡检不可用：%s" % exc}

    order = {"ok": 0, "unknown": 1, "warn": 2, "fail": 3}
    worst = max(blocks.values(), key=lambda b: order.get(b.get("status"), 0))
    # F-96：技术健康与业务健康分开给。总 status 只反映**技术**，业务阻断放到
    # business.state，避免"门禁在正常拦截"被当成容器故障，也避免受控跳过被
    # 当成发布成功。
    business_state = {"ok": "ok", "blocked": "warn", "stale": "warn",
                      "anomaly": "fail"}.get(business.get("state"), "unknown")
    # F-111：technical 块不进 worst 时，technical_status=fail 也照样 200——
    # 端点只看 blocks。这里合成 status_effective（blocks ∪ technical 取最差），
    # 供 HTTP 503 判据；status / technical_status 原值保留给读表的人。
    tech_status = technical.get("status") or "unknown"
    status_effective = (worst.get("status", "unknown")
                        if order.get(worst.get("status"), 0) >= order.get(tech_status, 0)
                        else tech_status)
    # 同一行 run 在 checks.run 与 technical 上必须给同一个分类，不一致要自己说出来。
    run_outcome = (blocks.get("run") or {}).get("outcome") or {}
    tech_outcome = (technical.get("last_run_outcome") or {})
    if (run_outcome.get("outcome") or "none") != (tech_outcome.get("outcome") or "none"):
        technical.setdefault("problems", []).append(
            "checks.run 与 technical.last_run_outcome 分类不一致（%s vs %s）"
            % (run_outcome.get("outcome") or "none", tech_outcome.get("outcome") or "none"))
        if status_effective != "fail":
            status_effective = "warn"
    return {
        "generated_at": now.isoformat(timespec="seconds"),
        "status": worst.get("status", "unknown"),
        "status_effective": status_effective,
        "technical_status": technical.get("status"),
        "business_status": business_state,
        "business_state": business.get("state"),
        "stale_minutes": minutes,
        "reaped": reaped,
        "technical": technical,
        "business": business,
        "checks": blocks,
    }
