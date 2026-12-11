"""日更管线：一次跑完「当日快照 → 增量指标 → 融合 → 筛选 → 发布 → 跟踪记账」。

设计要点（对应 ADR-020）：
- 净值当日增量走 B1 全市场快照（一次请求），不再逐只抓 pzd（7.4k 只 ≈ 3.7GB/天）；
- **没有新业务日就不发布**：返回 status=controlled_skip，绝不生成一份"看起来更新了"的快照；
- 每个阶段各自一个 run_id，失败时旧发布仍然有效（发布是唯一提交点，见 ADR-010）；
- 跟踪榜记账发生在发布成功之后，幂等键是 publication_id。
"""
from __future__ import annotations

import hashlib
import json
import time
from datetime import date, timedelta
from typing import Any

from . import (collect, coverage_policy, db, factors as factors_mod, freshness, fundtypes,
               lock as lock_mod, maintenance, multisource, navresolve, ops_health, publish,
               quality as quality_mod, runcontext, tracker)
from .fetch.http import Fetcher
from .fuse import run_fuse
from .metrics import consistency as metrics_consistency
from .metrics import engine as metrics_engine
from .screen import engine as screen_engine
from .screen import thresholds as screen_thresholds


def batch_id_for(as_of: str) -> str:
    """日更批次号：带契约版本，换口径时自然生成新批次。

    不能只用 as_of：2026-11-02 已有一个冻结在 v8 的批次，v10 日更复用同名
    批次会触发 batch_screen_contract_mismatch，整个 screen 阶段直接失败。
    """
    return "daily-%s-%s" % (as_of, screen_engine.T.SCREEN_CONTRACT.split("-")[2])


def _maybe_collect_lifecycle(conn, fetcher, *, today: str, stages: list[dict[str, Any]]) -> None:
    """生命周期公告按月增量采集；失败只记 stage，不阻断日更。"""
    try:
        last = conn.execute(
            "SELECT MAX(created_at) FROM fund_lifecycle WHERE source LIKE 'csrc_eid:%'"
        ).fetchone()[0]
        if last and str(last)[:10] >= (date.fromisoformat(today) - timedelta(days=30)).isoformat():
            return
        from . import lifecycle_csrc
        start = (date.fromisoformat(today) - timedelta(days=45)).isoformat()
        out = lifecycle_csrc.collect(fetcher, start=start, end=today, parse_pdfs=True)
        stages.append({"stage": "lifecycle", "ok": bool(out.get("ok")),
                       "rows": out.get("rows"), "funds": out.get("funds"),
                       "pdf_ok": out.get("pdf_ok"), "pdf_fail": out.get("pdf_fail")})
    except Exception as exc:                                 # noqa: BLE001
        stages.append({"stage": "lifecycle", "ok": False, "error": str(exc)[:200]})


def _rotating_sample(codes, business_date: str, n: int) -> list[str]:
    """按业务日确定性地轮换抽样：同一天重跑取到同一批，跨天自动换一批。

    固定取前 N 只会让跨源证据永远停在同样的几只基金上，轮换才能逐步覆盖全池。
    """
    ordered = sorted(set(codes))
    if not ordered or n <= 0:
        return []
    if n >= len(ordered):
        return ordered
    start = int(hashlib.sha1(str(business_date).encode("utf-8")).hexdigest()[:8], 16) % len(ordered)
    return [ordered[(start + i) % len(ordered)] for i in range(n)]


def _codes(conn, types=None) -> list[str]:
    clause, params = fundtypes.where(types, column="type_group")
    # 已清盘/合并基金只服务历史回测，不参与当日指标计算（其净值停在清盘日）。
    active = freshness._active_clause(conn)
    return [r["fcode"] for r in conn.execute(
        f"SELECT f.fcode FROM fund f WHERE {clause}{active} ORDER BY f.fcode", params)]


def snapshot_skip_decision(snap, *, nav_date=None):
    """F-39：快照标签未通过日期证据校验时，本轮必须整体延后。

    返回 None 表示可以继续；否则返回要写进 run notes 的 detail。
    判定只看 collect 给出的 write_policy（verdict==normal 才是 label_verified），
    这里不重复实现日期语义，避免两处判据漂移。
    """
    if snap.get("write_policy") == "label_verified":
        return None
    return {"status": "controlled_skip",
            "reason": "unverified_snapshot_label",
            "verdict": snap.get("verdict"),
            "verdict_reason": snap.get("verdict_reason"),
            "cur_ratio": snap.get("verdict_cur_ratio"),
            "prev_ratio": snap.get("verdict_prev_ratio"),
            "sample": snap.get("verdict_sample"),
            "deferred_rows": snap.get("deferred_rows"),
            "showday": snap.get("showday"),
            "nav_date": nav_date if nav_date is not None else snap.get("nav_date"),
            "raw_sha256": snap.get("raw_sha256")}


def skip_decision(*, as_of, prev_max, prev_effective, metric_current_pct,
                  force: bool = False, min_metric_pct: float = 90.0,
                  scope_coverage_pct=None, min_scope_pct: float = 90.0,
                  same_day_revisions: int = 0):
    """判定本轮能否控制性跳过（没有新有效净值日）。

    返回 (skip, reason)。reason 会原样写进 run.notes 与返回值，便于事后追责：
      force / no_prev_max / new_effective_date / no_metric / metric_below_threshold
      / no_new_effective_date
    跳过只允许发生在"有效净值日没有前进 **且** 指标已经跟上"时；指标没跟上
    说明上一轮没算完，必须继续跑，不能被 skip 掩盖。
    """
    if force:
        return False, "force"
    if not prev_max:
        return False, "no_prev_max"
    if not as_of or as_of > (prev_effective or ""):
        return False, "new_effective_date"
    # F-30 第一层不得吞掉同日真实修订（Stage 6.4 §九）：净值日没前进，但上一次发布
    # 之后同一 nav_date 上有行被改写（fund_nav_revision.detected_at 晚于发布时刻），
    # 说明正式数据本身变了，必须继续跑到第二层签名判定，不能在这里跳过。
    if same_day_revisions:
        return False, "same_day_revision"
    # F-30 第一层（Stage 6.3）：跳过判定必须与发布同口径。旧实现只看指标覆盖率，
    # 采集阶段 written/universe 与发布池不同源（12-09 07:30 快照 7,771/8,754=88.77%
    # vs 发布口径 7,502/8,228=91.18%），同一决策在两套分母间摇摆。这里统一取
    # run_context 的 screening 覆盖率；覆盖不足必须继续采集。
    if scope_coverage_pct is not None and float(scope_coverage_pct) < float(min_scope_pct):
        return False, "scope_coverage_below_threshold"
    if metric_current_pct is None:
        return False, "no_metric"
    if metric_current_pct < min_metric_pct:
        return False, "metric_below_threshold"
    return True, "no_new_effective_date"


def run(cfg, conn, *, types: str | None = None, force: bool = False, skip_publish: bool = False,
        verbose: bool = True, source: str = "manual",
        business_date: str | None = None) -> dict[str, Any]:
    """日更入口：先拿跨进程互斥锁，再进真正的实现。

    A5 / F-11：容器内 scheduler、docker compose run 一次性任务、CLI 手动 daily、
    人工补跑都会走到这里。锁在 DB 里，所以容器内外、不同进程看到的是同一把；
    抢不到锁的那一轮直接返回 locked_out，不建 run、不动数据。
    """
    def say(msg: str) -> None:
        if verbose:
            print(msg, flush=True)

    ttl = 1800
    try:
        ttl = int((cfg.get("daily", default={}) or {}).get("lock_ttl_seconds", 1800))
    except Exception:                                        # noqa: BLE001
        ttl = 1800
    lease = lock_mod.Lease(conn, lock_mod.DAILY_LOCK, ttl=ttl)
    try:
        lease.__enter__()
    except lock_mod.LockHeld as exc:
        say(f"已有日更在运行，本轮不启动：{exc}")
        return {"status": "locked_out", "reason": "lock_held",
                "holder": exc.holder, "stages": []}
    try:
        return _run_inner(cfg, conn, types=types, force=force, business_date=business_date,
                          skip_publish=skip_publish, verbose=verbose, source=source,
                          lease=lease)
    finally:
        lease.__exit__(None, None, None)


def previous_effective_date(conn, type_codes, prev_max):
    """上一轮"有效净值日"必须与发布/门禁同口径（F-30 第一层 / F-04）。

    旧实现用 freshness.effective_nav_date 在**全活跃宇宙**上按 90% 阈值算：
    2026-12-08 只有 88.70%（分母含按周披露与从未披露的基金），于是有效日被
    算成 2026-12-04，`as_of <= prev_effective` 永远不成立，skip 分支不可达，
    同一个净值日被反复发布（gen95/gen96 即此）。发布与 gate 用的是
    run_context_v2 的 nav_as_of，这里优先取同一口径；没有上下文时才退回
    freshness 估算。返回 (date, source)，source ∈ run_context / freshness / no_data。
    """
    try:
        ctx = runcontext.latest_published(conn)
    except Exception:                                    # noqa: BLE001
        ctx = None
    if ctx and ctx.get("nav_as_of"):
        return ctx["nav_as_of"], "run_context"
    if not prev_max:
        return None, "no_data"
    return freshness.effective_nav_date(conn, types=type_codes, as_of=prev_max), "freshness"


def _same_day_revision_count(conn, as_of) -> int:
    """上一次 committed 发布之后，同一 nav_date 上有多少行被修订过（F-30 第一层）。

    只看"日期有没有前进"会把同日真实修订当成无变化。修订事件有 detected_at，
    发布有 created_at，两者直接可比；表缺失（老库/测试桩）时按 0 处理，
    宁可多跑一轮，也不能把真实修订跳过去。
    """
    if not as_of:
        return 0
    try:
        last = conn.execute(
            "SELECT MAX(created_at) FROM publication WHERE status='committed'").fetchone()
        last_at = last[0] if last else None
        if not last_at:
            return 0
        row = conn.execute(
            "SELECT COUNT(*) FROM fund_nav_revision WHERE nav_date=? AND detected_at > ?",
            (str(as_of)[:10], last_at)).fetchone()
        return int(row[0] or 0) if row else 0
    except Exception:                                        # noqa: BLE001
        return 0


PENDING_DISCLOSURE_FLOOR = 0.50


def _fuse_stats(fused: dict[str, Any]) -> dict[str, Any]:
    """把 run_fuse 的平铺返回整理成日志/阶段计数。

    F-68（Stage 6.10）：run_fuse 的真实结构是 coverage.build_report() 的结果，
    各阶段统计嵌在 fused["stages"] 下（identity/purge/share_classes/profile/...），
    而"基金/画像/冲突/覆盖"的权威计数分别是顶层 funds_ok、stages.profile.profiles、
    顶层 profile_conflicts、stages.coverage.funds。旧代码读
    fused["stages"]["profile"]["written"] 与 fused["funds"]（不存在的键），
    日更日志长期打印"融合：基金 None 只，画像 None 条"。缺键给 None，不编造 0。
    """
    stages = (fused or {}).get("stages") or {}
    prof = stages.get("profile") or {}
    cov = stages.get("coverage") or {}
    return {"funds": (fused or {}).get("funds_ok"),
            "profiles": prof.get("profiles"),
            "conflicts": (fused or {}).get("profile_conflicts"),
            "coverage": cov.get("funds")}


def publish_gate(ctx: dict[str, Any], *, mode: str | None = None) -> dict[str, Any]:
    """发布资格：唯一判定入口（Stage 6.10 §8.4 起分 legacy / active_pilot / formal）。

    旧实现是 `legacy_ok or policy_ok`——旧 90% 线一旦通过，到期 97% 线不足也照样
    放行，等于让旧规则绕过受控试点的到期保护线。现在 allowed 只由 mode 决定，
    另一条线降级为读数（同时留在返回值里可复核）：

    * legacy       旧 90% 单独决定
    * active_pilot 双门禁单独决定（默认档）
    * formal       两条都要通过
    """
    sd = (ctx.get("coverage_report") or {}).get("should_disclose") or {}
    policy = ctx.get("coverage_policy") or {}
    legacy = sd.get("publish_qualified")
    m = str(mode or ctx.get("coverage_policy_mode") or policy.get("mode")
            or coverage_policy.normalize_mode(None))
    gate = coverage_policy.gate_decision(
        m, legacy_qualified=(None if legacy is None else bool(legacy)), policy=policy)
    return {**gate,
            "legacy_coverage_pct": sd.get("publish_coverage_pct"),
            "legacy_min_pct": round(100.0 * coverage_policy.LEGACY_MIN, 2)}


def policy_block_outcome(gate: dict[str, Any] | None) -> dict[str, Any] | None:
    """覆盖门禁拦下的轮次是**受控跳过**，不是失败。

    2026-12-11 21:30 窗口被记成 failed 的根因：runcontext 在 policy 不合格时清空
    nav_as_of，daily 落进 `not as_of` 分支，而 pending_disclosure_decision 只回答
    "要不要等披露"（no_deferral_needed），不区分"数据没到"与"程序出错"，于是
    采集其实已经完成的轮次被记成 failed，污染连续失败窗口计数与自然窗口验收。
    """
    gate = gate or {}
    blocked = list(gate.get("blocked_by") or [])
    if not blocked:
        return None
    return {"status": "controlled_skip", "reason": "coverage_below_publish_threshold",
            "blocked_by": blocked,
            "policy_blocked_by": list(gate.get("policy_blocked_by") or []),
            "legacy_qualified": gate.get("legacy_qualified"),
            "policy_qualified": gate.get("policy_qualified")}


def pending_disclosure_decision(ctx: dict[str, Any], snap: dict[str, Any],
                               published_nav: str | None,
                               *, floor: float | None = None) -> dict[str, Any]:
    """F-42 方案 D：把"采集"与"发布资格"分开判定。

    背景：2026-12-09 21:30 那一轮真实披露还没完成（当日 88.19%），旧实现把
    "当日不够 90%" 解释成"该退到更旧的日期"，于是回退 12-04 重算指标并生成
    错误的正式筛选。方案 D 的判据是：候选日不够门槛 ≠ 可以往更旧的日子退。

    返回 {"defer": bool, ...}；defer=True 表示本轮安全结束采集、保留当前正式发布、
    明确记录"等待披露"，由下一个自然窗口重检。
    """
    need = float(ctx.get("min_coverage_pct") or 0) / 100.0
    not_before = ctx.get("not_before")
    rep = (ctx.get("coverage_report") or {}).get("should_disclose") or {}
    # 覆盖率必须与"有效日怎么选出来"同口径：选日用的是"有净值历史成员"分母
    # （eligible），所以这里也优先读 coverage_pct_eligible。用应披露全量分母
    # 会把 514 只从无净值的新基金算成缺口，把正常的晚间披露判成"数据故障"。
    rows = [r for r in (rep.get("by_date") or [])
            if not not_before or str(r["date"]) >= str(not_before)]
    cand = rows[0] if rows else None

    floor = PENDING_DISCLOSURE_FLOOR if floor is None else float(floor)
    if rep.get("effective_date"):
        # 选日已经成功（同日 eligible 口径达标），不存在"等待披露"这回事。
        return {"defer": False, "blocked_by": "no_deferral_needed",
                "effective_date": rep.get("effective_date"),
                "effective_coverage_pct": rep.get("effective_coverage_pct")}
    detail = {
        "reason": "deferred_pending_disclosure",
        "published_nav_as_of": published_nav,
        "not_before": not_before,
        "min_coverage_pct": round(need * 100.0, 2),
        "pending_floor_pct": round(floor * 100.0, 2),
        "candidate_date": cand["date"] if cand else None,
        "candidate_covered": cand["funds"] if cand else None,
        "candidate_coverage_pct": cand.get("coverage_pct") if cand else None,
        "candidate_coverage_pct_eligible": cand.get("coverage_pct_eligible") if cand else None,
        "universe": ctx.get("universe"),
        "snapshot_written": snap.get("written"),
        "snapshot_verdict": snap.get("verdict"),
        "by_date": rows[:5],
    }
    healthy = (snap.get("verdict") == "normal" and int(snap.get("written") or 0) > 0)
    if not healthy:
        detail["blocked_by"] = "snapshot_unhealthy"
        return {"defer": False, **detail}
    if cand is None:
        # 没有任何 ≥ 已发布日期的新数据：不是"退到更旧日期"的理由，是等数据。
        detail["blocked_by"] = "no_candidate_at_or_after_published"
        return {"defer": True, **detail}
    # P0-1：等待披露的判据必须与选日同源——全量应披露池。eligible 只写进
    # detail 供诊断，不能再用它把"未达 90%"解释成"已达标"。
    cov_pct = cand.get("coverage_pct")
    cov = float(cov_pct or 0) / 100.0
    if cov < floor:
        # 连一半都不到：这是真实的数据故障，不是"披露还没完成"。
        detail["blocked_by"] = "coverage_below_pending_floor"
        return {"defer": False, **detail}
    detail["blocked_by"] = "coverage_below_publish_threshold"
    return {"defer": True, **detail}


def _run_inner(cfg, conn, *, types: str | None = None, force: bool = False,
               skip_publish: bool = False, verbose: bool = True,
               source: str = "manual", lease=None,
               business_date: str | None = None) -> dict[str, Any]:
    started = time.monotonic()
    type_codes = fundtypes.resolve(types, cfg)
    types = ",".join(type_codes)              # 采集层按逗号分隔的前缀族工作
    # 回放/补跑：显式业务日只影响本轮，不改变已发布历史（--business-date）。
    # F-37：显式业务日 = 已授权的历史回放/修复入口，与生产自动 daily 路径隔离，
    # 只有它可以选比已发布 nav_as_of 更旧的有效净值日。
    explicit_business_date = business_date is not None
    business_date = business_date or db.today_cn()
    formula = cfg.get("risk", "formula_contract", default="fundana-risk-2026.11.3")
    prev_max = conn.execute("SELECT MAX(nav_date) FROM fund_nav_daily").fetchone()[0]
    prev_effective, prev_effective_source = previous_effective_date(conn, type_codes, prev_max)
    def say(msg: str) -> None:
        if verbose:
            print(msg, flush=True)

    def beat() -> None:
        """§七.1 阶段边界续期。必须走主连接：另开连接做心跳会让 WAL 读快照失效，
        主连接下一次写立刻 SQLITE_BUSY（详见 lock.Lease 类注释，2026-12-08 实测）。"""
        if lease is None:
            return
        try:
            if not lease.beat():
                say(f"锁续期被拒（{lease.lost_reason}）：本轮已失去 daily 锁，发布会被拦下")
        except Exception as exc:                             # noqa: BLE001
            say(f"锁续期失败（不阻断，发布提交前仍会校验）：{exc}")

    # §七.6 调度来源标记：容器调度器传 source=auto，人工/一次性任务默认 manual。
    run_id = db.start_run(conn, "daily", cfg.config_hash, cfg.code_version,
                          notes=f"types={types} force={force} trigger={source}")
    try:
        lock_mod.set_run_id(conn, lock_mod.DAILY_LOCK, run_id,
                            owner=(lease.owner if lease is not None else None))
    except Exception:                                        # noqa: BLE001
        pass
    stages = db.RunStages(conn, run_id)
    # P0-1 看门狗：先把上一轮被 OOM/重启打断、心跳早已停止的 run 收成
    # abandoned。必须在本次 run 之后做也无所谓（新 run 心跳是新鲜的），
    # 但要在任何"最近一次 run 状态"判断之前，否则僵尸会冒充运行中。
    try:
        reaped = ops_health.reap(conn, ops_health.stale_minutes(cfg))
        if reaped:
            stages.append({"stage": "watchdog", "ok": True,
                           "reaped": [r["run_id"] for r in reaped]})
            say(f"看门狗回收僵尸 run：{[r['run_id'] for r in reaped]}")
    except Exception as exc:                                 # noqa: BLE001
        stages.append({"stage": "watchdog", "ok": False, "error": str(exc)[:200]})
    fetcher = Fetcher(cfg, conn, run_id)
    # 名录与申赎状态都是"当日观测"，必须每天刷新：名录用于类型命名空间与新增基金，
    # 状态用于 L2 可投性门禁（否则 fuse 找不到当天的 business_date，universe 会变 0）。
    dir_res = collect.collect_directory(fetcher, business_date)
    stages.append({"stage": "directory", "ok": dir_res.get("ok"),
                   "rows": dir_res.get("rows")})
    if not dir_res.get("ok"):
        db.finish_run(conn, run_id, "failed", notes="directory_failed")
        return {"status": "failed", "stage": "directory", "run_id": run_id,
                "detail": dir_res, "stages": stages}
    st_res = collect.collect_status(fetcher, business_date)
    stages.append({"stage": "status", "ok": st_res.get("ok"), "rows": st_res.get("rows")})
    if not st_res.get("ok"):
        db.finish_run(conn, run_id, "failed", notes="status_failed")
        return {"status": "failed", "stage": "status", "run_id": run_id,
                "detail": st_res, "stages": stages}
    say(f"名录 {dir_res.get('rows')} 行，申赎状态 {st_res.get('rows')} 行")
    # 指数日线很小（三只共约 1.5 万行），每天整段覆盖；失败不阻断主流程，
    # 因子页会显示「没有因子数据」而不是让整次日更失败。
    try:
        idx_res = collect.collect_index(fetcher)
        stages.append({"stage": "index", "ok": idx_res.get("ok"),
                       "rows": idx_res.get("rows"),
                       "factor_ok": idx_res.get("factor_ok"),
                       "series": idx_res.get("series"),
                       "chinabond": idx_res.get("chinabond")})
    except Exception as exc:                                 # noqa: BLE001
        stages.append({"stage": "index", "ok": False, "error": str(exc)[:200]})
        say(f"指数日线采集失败（不阻断）：{exc}")
    snap = collect.collect_nav_snapshot(fetcher, business_date, types)
    stages.append({"stage": "snapshot", "ok": snap.get("ok"), "detail": snap})
    if not snap.get("ok"):
        db.finish_run(conn, run_id, "failed")
        return {"status": "failed", "stage": "snapshot", "run_id": run_id,
                "detail": snap, "stages": stages}
    nav_date = snap["nav_date"]
    # F-39：标签与数值语义不一致（suspect）或无法判定（unknown）时，本轮**一行都不写**，
    # 直接按 controlled_skip 收尾。不能退化成"用 showday[1] 继续跑"：那会把上一轮
    # 已经发布过的日期再发布一次，也会让 run_context 在缺当日证据的情况下前进。
    guard_detail = snapshot_skip_decision(snap, nav_date=nav_date)
    if guard_detail:
        detail = guard_detail
        stages.append({"stage": "snapshot_guard", "ok": True, **detail})
        db.finish_run(conn, run_id, "skipped", notes=json.dumps(detail, ensure_ascii=False)[:900])
        say(f"快照标签未通过日期证据校验（{snap.get('verdict')}/"
            f"{snap.get('verdict_reason')}），本轮延后不写：{snap.get('deferred_rows')} 行")
        return {"status": "controlled_skip", "run_id": run_id, "nav_date": nav_date,
                "reason": "unverified_snapshot_label", "stages": stages}
    # P0-2：未证实的平盘行只算观测。这里用带供应商日期的来源逐批复核，
    # 命中（同日 + 同值）才升级为 provider_dated；失败不阻断，未证实行继续
    # 留在库里并由门禁/缺口队列处理。
    if cfg.get("collect", "resolve_unproven", default=True):
        try:
            rv = navresolve.confirm(conn, fetcher, nav_date,
                                    max_codes=int(cfg.get("collect", "resolve_unproven_max",
                                                          default=3000)))
            stages.append({"stage": "nav_resolve", "ok": rv.get("ok"), "detail": rv})
            if rv.get("candidates"):
                say("未证实净值复核：候选 %d / 命中 %d / 日期不符 %d / 数值不符 %d"
                    % (rv["candidates"], rv["resolved"], rv["date_mismatch"],
                       rv["value_mismatch"]))
        except Exception as exc:                                  # noqa: BLE001
            stages.append({"stage": "nav_resolve", "ok": False, "error": str(exc)[:200]})

    # B1 的 showday 只有两日：短停机由 showday[1] 补前一交易日，跨多日停机时
    # 中间日仍缺失。这里只对候选池逐只回补，不阻断主流程；缺口本身会继续
    # 通过 data_quality/门禁暴露，不会被当成完整历史。
    if prev_max:
        try:
            bf = collect.backfill_nav_gaps(
                fetcher, business_date, prev_max, nav_date, types=types,
                max_funds=int(cfg.get("collect", "nav_backfill_max_funds", default=200)),
                min_ratio=float(cfg.get("collect", "nav_backfill_min_ratio", default=0.5)))
            stages.append({"stage": "nav_backfill",
                           "ok": bf.get("status") in ("ok", "not_needed"),
                           "detail": bf})
            if bf.get("attempted"):
                say(f"净值回补：缺失 {len(bf.get('missing') or [])} 个交易日，"
                    f"候选 {bf.get('attempted')} 只，成功 {bf.get('succeeded')}，"
                    f"失败 {bf.get('failed')}")
        except Exception as exc:                             # noqa: BLE001
            stages.append({"stage": "nav_backfill", "ok": False,
                           "error": str(exc)[:200]})
            say(f"净值回补失败（不阻断）：{exc}")
    # P0-1 缺口队列：回补只覆盖候选池，剩下的单日缺口过去只活在日志里。
    # 这里把"前后都有净值、只缺那一天"的 (基金, 交易日) 显式排队，先消费上一轮
    # 的队列，再把本轮新发现的缺口入队；失败只记 stage，绝不阻断日更。
    try:
        gap_max = int(cfg.get("collect", "gap_queue_max", default=500))
        gap_tries = int(cfg.get("collect", "gap_max_attempts", default=5))
        # 先按真实披露日历给队列打状态（due/not_due/not_expected），再消费：
        # 过去 63% 的重试发给了"本来就不该有净值"的日期（周更基金的非披露日）。
        cal = ops_health.refresh_gap_states(conn, as_of=nav_date)
        stages.append({"stage": "gap_calendar", "ok": True,
                       "checked": cal["checked"], "by_state": cal["by_state"],
                       "by_class": cal["by_class"]})
        say(f"缺口日历：{cal['checked']} 条 → {cal['by_state']}")
        consumed = ops_health.consume_gaps(
            conn, lambda code: collect.collect_pzd_one(fetcher, code, business_date,
                                                       force=True),
            limit=gap_max, max_attempts=gap_tries)
        # 新缺口在 run_context 建好之后再发现（要按应披露池 + 有效净值日算），
        # 旧实现只在"整日覆盖 < 50%"时才发现缺口，缺 30 只但覆盖 96% 就永远不入队。
        enqueued = 0
        stats = ops_health.gap_stats(conn)
        stages.append({"stage": "nav_gap_queue", "ok": True,
                       "consumed": consumed, "enqueued": enqueued, "open": stats["open"],
                       "oldest": stats["oldest_gap_date"],
                       "by_state": stats.get("by_state")})
        if consumed["attempted"]:
            say(f"缺口队列：重试 {consumed['attempted']} 条，补上 {consumed['resolved']}，"
                f"未解决 {stats['open']}（其中放弃重试 {stats['gave_up']}）")
    except Exception as exc:                                 # noqa: BLE001
        stages.append({"stage": "nav_gap_queue", "ok": False, "error": str(exc)[:200]})
        say(f"缺口队列处理失败（不阻断）：{exc}")
    # §13.1（Stage 6.9）：多源受控补缺。默认关闭（multi_source.<src>.enabled），
    # 打开后仍默认 dry_run。必须落在 run_context 之前 —— fuse 只写 nav 与
    # fusion_event、不重算指标；若在 metrics 之后再融合，本轮指标会漏掉新补的行，
    # 出现"净值有、指标无"的半截状态。
    try:
        ms = multisource.run(conn, cfg, fetcher, nav_date)
        stages.append({"stage": "multi_source", "ok": ms["ok"], "as_of": ms["as_of"],
                       "ran": ms["ran"], "sources": ms["sources"]})
        if ms["ran"]:
            say("多源补缺：%s" % json.dumps(ms["sources"], ensure_ascii=False)[:320])
    except Exception as exc:                                 # noqa: BLE001
        stages.append({"stage": "multi_source", "ok": False, "error": str(exc)[:200]})
        say(f"多源补缺失败（不阻断）：{exc}")
    # P0-01/P0-02（第三阶段）：在 metrics 之前**一次性**冻结本轮基金池与有效净值日。
    # 旧实现在这里算一次 effective_nav_date，screen 内部又算一次；fuse 阶段新入库的
    # 基金改变 universe 后，两次结果不同（12-07 → 12-04），同轮 as_of 漂移。
    # F-37（Stage 6.5）：候选有效净值日的下界 = 当前已发布 nav_as_of。
    # 只有显式业务日（历史回放/修复）才允许越过这个下界。
    published_ctx = None
    try:
        published_ctx = runcontext.latest_published(conn)
    except Exception as exc:                                 # noqa: BLE001
        say(f"读取已发布上下文失败（不阻断，按无下界处理）：{exc}")
    published_nav = (published_ctx or {}).get("nav_as_of")
    not_before = None if explicit_business_date else published_nav
    ctx = runcontext.build(conn, cfg, run_id, nav_date, type_codes, not_before=not_before)
    # A4：有效净值日只能来自本轮快照。旧代码写 "or nav_date"，覆盖不足时会拿
    # 快照日顶替，凭空造出一个"达到 90% 的有效净值日"，门禁据此放行。
    as_of = ctx.get("nav_as_of")
    if as_of and published_nav and str(as_of) < str(published_nav):
        # 兜底断言：not_before 已经拦过一层，这里再挡一次，绝不允许拿旧日期
        # 重算指标/冻结阈值/正式筛选（2026-12-09 21:30 事故的根因）。
        detail = {"reason": "candidate_before_published", "nav_date": nav_date,
                  "candidate_nav_as_of": as_of, "published_nav_as_of": published_nav,
                  "context_id": ctx.get("context_id")}
        stages.append({"stage": "run_context", "ok": False, **detail})
        db.finish_run(conn, run_id, "skipped",
                      notes=json.dumps(detail, ensure_ascii=False)[:900])
        say(f"候选有效净值日 {as_of} 早于已发布 {published_nav}，本轮不推进：{detail['reason']}")
        return {"status": "controlled_skip", "run_id": run_id, "nav_date": nav_date,
                "reason": "candidate_before_published", "stages": stages}
    # P0-1：选日合格 ≠ 允许发布。选日分母是 eligible（F-37），发布门槛认
    # 应披露池全量；两者不一致时安全等待披露，不拿口径把 90% 做上去。
    _sd = (ctx.get("coverage_report") or {}).get("should_disclose") or {}
    # D-56（Stage 6.8）：旧 90% 全量线在非周五结构性不可达（12-09 89.44%），
    # 但到期覆盖率 99.36%。coverage_policy 双门禁（到期 97% + 全量 88%）通过时
    # 视为发布资格成立；两条都不通过时仍按等待披露处理，不降门槛。
    _gate = publish_gate(ctx, mode=coverage_policy.mode_from_config(cfg))
    _policy_ok = _gate["policy_qualified"]
    if as_of and _sd and not _gate["allowed"]:
        detail = {"reason": "coverage_below_publish_threshold", "nav_date": nav_date,
                  "candidate_nav_as_of": as_of, "context_id": ctx.get("context_id"),
                  "min_coverage_pct": ctx.get("min_coverage_pct"),
                  "candidate_coverage_pct": _sd.get("publish_coverage_pct"),
                  "candidate_coverage_pct_eligible": _sd.get("effective_coverage_pct_eligible"),
                  "universe": ctx.get("universe"),
                  "coverage_policy_mode": _gate.get("mode"),
                  "coverage_gate_allowed": _gate.get("allowed"),
                  "legacy_qualified": _gate.get("legacy_qualified"),
                  "coverage_policy_qualified": _policy_ok,
                  "coverage_policy_blocked_by": _gate.get("policy_blocked_by"),
                  "coverage_gate_blocked_by": _gate.get("blocked_by"),
                  "published_nav_as_of": published_nav}
        stages.append({"stage": "deferred_pending_disclosure", "ok": True, **detail})
        db.finish_run(conn, run_id, "skipped",
                      notes=json.dumps(detail, ensure_ascii=False)[:900])
        say(f"有效日 {as_of} 全量覆盖 {detail['candidate_coverage_pct']}% < "
            f"{detail['min_coverage_pct']}%，本轮等待披露完成，保留已发布 {published_nav}")
        return {"status": "deferred_pending_disclosure", "run_id": run_id,
                "nav_date": nav_date, "published_nav_as_of": published_nav,
                "reason": "coverage_below_publish_threshold", "stages": stages}
    if not as_of:
        # F-42 方案 D：当日披露还没完成时安全等待，而不是退回更旧的日期。
        floor = cfg.get("collect", "pending_disclosure_floor", default=PENDING_DISCLOSURE_FLOOR)
        decision = pending_disclosure_decision(ctx, snap, published_nav, floor=floor)
        detail = {"nav_date": nav_date, "context_id": ctx.get("context_id"),
                  "min_coverage_pct": ctx.get("min_coverage_pct"),
                  "coverage_pct": ctx.get("coverage_pct"),
                  "by_date": (ctx.get("by_date") or [])[:5],
                  "universe": ctx.get("universe"), **decision}
        detail.pop("defer", None)
        if decision["defer"]:
            stages.append({"stage": "deferred_pending_disclosure", "ok": True, **detail})
            db.finish_run(conn, run_id, "skipped",
                          notes=json.dumps(detail, ensure_ascii=False)[:900])
            say(f"快照 {nav_date} 当日披露未完成（候选 {detail.get('candidate_date')} "
                f"覆盖 {detail.get('candidate_coverage_pct')}% < "
                f"{detail.get('min_coverage_pct')}%），本轮安全等待下一窗口，"
                f"保留已发布 {published_nav}")
            return {"status": "deferred_pending_disclosure", "run_id": run_id,
                    "nav_date": nav_date, "published_nav_as_of": published_nav,
                    "reason": detail.get("blocked_by"), "stages": stages}
        block = policy_block_outcome(_gate)
        if block is not None:
            # 采集已完成、只是当日数据不满足发布资格：受控跳过，不记 failed。
            detail.update(block)
            stages.append({"stage": "run_context", "ok": True, "blocked": True, **detail})
            db.finish_run(conn, run_id, "skipped",
                          notes=json.dumps(detail, ensure_ascii=False)[:900])
            say(f"快照 {nav_date} 覆盖门禁未通过（{','.join(block['blocked_by'])}），"
                f"本轮受控跳过，保留已发布 {published_nav}")
            return {"status": "controlled_skip", "run_id": run_id, "nav_date": nav_date,
                    "published_nav_as_of": published_nav, **block, "stages": stages}
        # F-96：覆盖率证据自己判了不合格（status 非 qualified 且有明确原因码，例如
        # due_coverage_below_97）时，这是**发布资格门禁拦截**而不是程序故障：
        # 采集已完成，本该记 skipped。2026-12-11 21:30 就是这一支被记成 failed，
        # 让 healthcheck 长期判死。真异常（异常抛出/日期冲突）不走这里。
        from . import coverage_evidence as coverage_evidence_mod
        _ev = ctx.get("coverage_evidence") or {}
        _ev_codes = [str(c) for c in (_ev.get("blocked_by") or []) if c]
        if _ev and _ev.get("status") not in (None, coverage_evidence_mod.STATUS_QUALIFIED) \
                and _ev_codes:
            detail.update({"reason": "coverage_below_publish_threshold",
                           "coverage_evidence_id": _ev.get("evidence_id"),
                           "coverage_evidence_status": _ev.get("status"),
                           "coverage_evidence_blocked_by": _ev_codes,
                           "target_nav_date": _ev.get("target_nav_date")})
            stages.append({"stage": "run_context", "ok": True, "blocked": True, **detail})
            db.finish_run(conn, run_id, "skipped",
                          notes=json.dumps(detail, ensure_ascii=False)[:900])
            say(f"快照 {nav_date} 覆盖证据不合格（{','.join(_ev_codes)}），"
                f"本轮受控跳过，保留已发布 {published_nav}")
            return {"status": "controlled_skip", "run_id": run_id, "nav_date": nav_date,
                    "published_nav_as_of": published_nav,
                    "reason": "coverage_below_publish_threshold",
                    "blocked_by": _ev_codes, "stages": stages}
        detail["reason"] = "no_effective_nav_date"
        stages.append({"stage": "run_context", "ok": False, **detail})
        db.finish_run(conn, run_id, "failed",
                      notes=json.dumps(detail, ensure_ascii=False)[:900])
        say(f"快照 {nav_date} 未达到覆盖率门槛且不属等待披露，本轮不发布：{detail}")
        return {"status": "failed", "stage": "run_context", "run_id": run_id,
                "detail": "no_effective_nav_date", "stages": stages}
    stages.append({"stage": "run_context", "ok": bool(ctx.get("nav_as_of")),
                   "nav_as_of": ctx.get("nav_as_of"), "universe": ctx.get("universe"),
                   "coverage_pct": ctx.get("coverage_pct"),
                   "universe_hash": (ctx.get("universe_hash") or "")[:12],
                   "by_reason": ctx.get("by_reason")})
    beat()
    say(f"快照 {nav_date}：本类型写入 {snap['written']} 行（全市场 {snap['snapshot_rows']} 行），"
        f"基金池 {ctx.get('universe')} 只，有效净值日 {as_of}"
        f"（覆盖 {ctx.get('coverage_pct')}%）")
    # C 批 F-06：按基金逐个发现缺口。旧实现只在"整交易日覆盖 < 50%"时才发现，
    # 且要求基金前后都有净值——缺 30 只但整日覆盖 96%、或新基金还没净值，都不入队。
    try:
        gap_max = int(cfg.get("collect", "gap_queue_max", default=500))
        disc = ops_health.discover_gaps(
            conn, cfg, nav_date, as_of=as_of, types=type_codes, limit=gap_max,
            context_id=ctx.get("context_id"),
            lookback_days=int(cfg.get("collect", "gap_lookback_days", default=5)))
        stages.append({"stage": "nav_gap_discover", "ok": True, **disc})
        if disc.get("enqueued"):
            say(f"缺口发现：当天缺 {disc['missing_on_as_of']} 只，历史单日 "
                f"{disc['historical_gap']} 条，从未净值 {disc['never_nav']} 只，"
                f"新入队 {disc['enqueued']}")
    except Exception as exc:                                 # noqa: BLE001
        stages.append({"stage": "nav_gap_discover", "ok": False, "error": str(exc)[:200]})
    if prev_max and as_of and as_of <= (prev_effective or ""):
        # 有效日没前进时，只有指标还没跟上才需要继续跑；否则控制性跳过。
        cov = freshness.metric_coverage(conn, as_of, formula_contract=formula, types=type_codes)
        current = cov.get("current_pct")
        scope_cov = ctx.get("coverage_pct")
        min_scope = float(cfg.get("screen", "metric_coverage_min", default=0.90)) * 100.0
        rev_n = _same_day_revision_count(conn, as_of)
        skip, skip_reason = skip_decision(
            as_of=as_of, prev_max=prev_max, prev_effective=prev_effective,
            metric_current_pct=current, force=force,
            scope_coverage_pct=scope_cov, min_scope_pct=min_scope,
            same_day_revisions=rev_n)
        if skip:
            # U-04：跳过原因必须可追溯。旧实现只写 status=skipped，notes 里只有
            # "types=bond force=False"，晚间任务为什么跳过完全看不出来。
            detail = {"nav_date": nav_date, "as_of": as_of,
                      "prev_max_nav_date": prev_max, "prev_effective_date": prev_effective,
                      "prev_effective_source": prev_effective_source,
                      "metric_current_pct": current, "universe": ctx.get("universe"),
                      "coverage_pct": ctx.get("coverage_pct"),
                      "scope_coverage_pct": scope_cov, "min_scope_pct": min_scope,
                      "snapshot_written": snap.get("written"),
                      "snapshot_universe": snap.get("universe"),
                      "universe_hash": (ctx.get("universe_hash") or "")[:12],
                      "by_reason": ctx.get("by_reason"),
                      "same_day_revisions": rev_n,
                      "reason": skip_reason}
            stages.append({"stage": "controlled_skip", "ok": True, **detail})
            db.finish_run(conn, run_id, "skipped", notes=json.dumps(detail, ensure_ascii=False))
            return {"status": "controlled_skip", "run_id": run_id, "nav_date": nav_date,
                    "as_of": as_of, "prev_max_nav_date": prev_max,
                    "prev_effective_date": prev_effective,
                    "reason": skip_reason, "stages": stages}
    # 注意：这里不能提前把 run 标 success。2026-11-03 的日更在 screen 阶段
    # 因批次契约冲突失败，但 run 仍显示 success，掩盖了真实故障。

    # §16.1 跨源核对：E3 状态快照 vs B1 净值快照，同一事实两个端点各取一遍。
    # 失败不阻断（第二来源不可用属可降级），但门禁会据此记 warning 甚至 block。
    try:
        from .validate import cross as cross_mod
        cc = cross_mod.check_daily(conn, business_date, cfg, run_id=run_id,
                                   nav_as_of=as_of)
        stages.append({"stage": "cross_check", "ok": True, "batch_id": cc.get("batch_id"),
                       "written": cc.get("written"),
                       "mismatch": cc.get("mismatch"), "missing": cc.get("missing"),
                       "date_shift_confirmed": cc.get("date_shift_confirmed"),
                       "date_shift_suspected": cc.get("date_shift_suspected")})
        say(f"跨源核对：{cc.get('written')} 行，不一致 {cc.get('mismatch')}，"
            f"缺一侧 {cc.get('missing')}")
    except Exception as exc:                                 # noqa: BLE001
        stages.append({"stage": "cross_check", "ok": False, "error": str(exc)[:200]})
        say(f"跨源核对失败（不阻断，门禁会记录）：{exc}")

    # 跨源抽样（P0-03）：上面那一步只比东财自家的两份快照，属于同源内部一致性。
    # 真正的外部证据必须来自第二家供应商，所以每天轮换抽 N 只做抽样深检。
    # 抽样失败只降级（degraded），不阻断日更；门禁会据此记 warn/block。
    try:
        sample_n = int((cfg.get("validation", default={}) or {}).get(
            "daily_cross_sample", 12))
    except Exception:                                        # noqa: BLE001
        sample_n = 12
    pool = ctx.get("included") or []
    if sample_n > 0 and pool:
        sample = _rotating_sample(pool, business_date, sample_n)
        try:
            from .validate import cross as cross_mod
            cs = cross_mod.check_sample(conn, cfg, sample, run_id, days=60,
                                        business_date=business_date)
            stages.append({"stage": "cross_sample", "ok": True, "codes": len(sample),
                           "batch_id": cs.get("batch_id"),
                           "written": cs.get("written"), "degraded": cs.get("degraded"),
                           "missing": cs.get("missing"),
                           "vendors": cs.get("vendors"),
                           "mismatch": cs.get("mismatch"), "sources": cs.get("sources")})
            say(f"跨源抽样：{len(sample)} 只，{cs.get('written')} 行，"
                f"不一致 {cs.get('mismatch')}，降级 {cs.get('degraded')}")
        except Exception as exc:                             # noqa: BLE001
            stages.append({"stage": "cross_sample", "ok": False, "error": str(exc)[:200]})
            say(f"跨源抽样失败（不阻断，门禁会记录）：{exc}")

    beat()
    # 指标只算本轮冻结池内的基金：与 screen 的候选母体、覆盖率分母完全同一份名单。
    codes = ctx.get("included") or _codes(conn, type_codes)
    t0 = time.monotonic()
    ok = fail = stale = 0
    for code in codes:
        try:
            res = metrics_engine.compute_fund(conn, cfg, code, as_of)
        except Exception:                                   # noqa: BLE001
            fail += 1
            continue
        if res.get("ok"):
            ok += 1
        elif res.get("reason") == "no_nav":
            # 停更/清盘/长期无净值的基金：窗口内没有净值是正常事实，不是计算错误。
            # 旧口径把它们算成 failed，导致 metrics 阶段每天都 ok=False，
            # 真正需要告警的错误被这 100+ 条噪声埋掉。
            stale += 1
        else:
            fail += 1
    conn.commit()
    # F-44（§八）：指标与输入的一致性。净值被撤销/修订/回滚之后，旧指标必须归档
    # 重算——"有指标行"不等于"输入仍然有效"。廉价 SQL 查 input_row_missing 全库跑，
    # nav_sig 指纹校验只抽样本轮池的前 200 只（逐只重算是 O(序列长度)）。
    try:
        cons = metrics_consistency.sweep(conn, cfg, as_of=as_of,
                                        codes=list(codes)[:200], sig_limit=200)
        stages.append({"stage": "metric_consistency", "ok": True, **cons})
        if cons.get("stale"):
            say(f"指标失效：{cons['stale']} 行 → 归档 {cons['archived']}、"
                f"重算 {cons['recomputed']}（{cons.get('by_reason')}）")
    except Exception as exc:                                 # noqa: BLE001
        stages.append({"stage": "metric_consistency", "ok": False, "error": str(exc)[:200]})
        say(f"指标一致性巡检失败（不阻断，门禁会复核）：{exc}")
    runcontext.record_metric_as_of(conn, nav_date, as_of)
    stages.append({"stage": "metrics", "ok": fail == 0, "funds": len(codes), "computed": ok,
                   "skipped_no_nav": stale, "failed": fail,
                   "elapsed_s": round(time.monotonic() - t0, 1)})
    say(f"指标：{ok} 只完成 / {stale} 只无净值跳过 / {fail} 只失败，"
        f"{time.monotonic() - t0:.1f}s")
    beat()
    if codes and ok == 0 and stale == 0:
        db.finish_run(conn, run_id, "failed", notes="metrics_all_failed")
        return {"status": "failed", "stage": "metrics", "run_id": run_id,
                "detail": {"funds": len(codes), "failed": fail}, "stages": stages}

    # 可比性旗标必须与指标同批刷新。此前只有 CLI 会刷新，日更筛选读到的是
    # 旧 as_of/旧契约的快照，P0-2 的 3 年门槛会悄悄失效。
    try:
        from .metrics import comparability
        t0 = time.monotonic()
        comp = comparability.refresh(conn, as_of=as_of, formula_contract=formula)
        stages.append({"stage": "comparability", "ok": True, "as_of": comp["as_of"],
                       "rows": comp["rows"], "comparable": comp["comparable"],
                       "flagged": comp["flagged"],
                       "elapsed_s": round(time.monotonic() - t0, 1)})
        say(f"可比性：{comp['rows']} 只，可比 {comp['comparable']}，"
            f"{time.monotonic() - t0:.1f}s")
    except Exception as exc:                                 # noqa: BLE001
        stages.append({"stage": "comparability", "ok": False, "error": str(exc)[:200]})
        db.finish_run(conn, run_id, "failed", notes="comparability_failed")
        return {"status": "failed", "stage": "comparability", "run_id": run_id,
                "detail": {"error": str(exc)[:200]}, "stages": stages}

    # 风格因子归因：只读净值+指数，不参与筛选/发布；失败不阻断日更。
    try:
        t0 = time.monotonic()
        fac = factors_mod.compute(conn, cfg, as_of=as_of, types=type_codes)
        stages.append({"stage": "factors", "ok": True, "computed": fac.get("computed"),
                       "reliable": fac.get("reliable"), "skipped": fac.get("skipped"),
                       "elapsed_s": round(time.monotonic() - t0, 1)})
        say(f"因子：{fac.get('computed')} 只（可靠 {fac.get('reliable')}），"
            f"{time.monotonic() - t0:.1f}s")
    except Exception as exc:                                 # noqa: BLE001
        stages.append({"stage": "factors", "ok": False, "error": str(exc)[:200]})
        say(f"因子计算失败（不阻断）：{exc}")

    # 长期质量指标：36 个月 MRAR(2)，只写质量表，不参与筛选/发布；失败不阻断日更。
    try:
        t0 = time.monotonic()
        q = quality_mod.compute_mrar(conn, cfg, as_of=as_of, types=type_codes)
        stages.append({"stage": "mrar", "ok": True, "computed": q.get("computed"),
                       "skipped": q.get("skipped"),
                       "elapsed_s": round(time.monotonic() - t0, 1)})
        say(f"MRAR：{q.get('computed')} 只（跳过 {q.get('skipped')}），"
            f"{time.monotonic() - t0:.1f}s")
    except Exception as exc:                                 # noqa: BLE001
        stages.append({"stage": "mrar", "ok": False, "error": str(exc)[:200]})
        say(f"MRAR 计算失败（不阻断）：{exc}")

    fuse_run = db.start_run(conn, "fuse", cfg.config_hash, cfg.code_version, notes="daily")
    try:
        fused = run_fuse(conn, cfg, fuse_run, business_date, types=set(type_codes))
    except Exception as exc:                                 # noqa: BLE001
        db.finish_run(conn, fuse_run, "failed", notes="fuse_exception")
        db.finish_run(conn, run_id, "failed", notes="fuse_exception")
        stages.append({"stage": "fuse", "ok": False, "error": str(exc)[:200]})
        return {"status": "failed", "stage": "fuse", "run_id": run_id,
                "detail": str(exc)[:200], "stages": stages}
    db.finish_run(conn, fuse_run, "success")
    _fs = _fuse_stats(fused)
    stages.append({"stage": "fuse", "ok": True, "run_id": fuse_run, **_fs})
    say(f"融合：基金 {_fs['funds']} 只，画像 {_fs['profiles']} 条，"
        f"冲突 {_fs['conflicts']}，覆盖 {_fs['coverage']} 只")

    beat()
    screen_run = db.start_run(conn, "screen", cfg.config_hash, cfg.code_version,
                              notes="daily")
    # 批次号必须带契约版本：2026-11-02 已有一个冻结在 v8 的同名批次，
    # 直接复用会触发 batch_screen_contract_mismatch；带口径后换口径自然生成新批次。
    # 同日换过配置就不能复用旧批次的分位线：resolve_batch_id 在配置不一致时
    # 派生 <base>-c<hash8>，两套配置各留一份阈值（B1 / F-15）。
    batch_id = screen_engine.resolve_batch_id(conn, batch_id_for(as_of), cfg.config_hash)
    try:
        result = screen_engine.run_screen(conn, cfg, screen_run, business_date, formula,
                                          batch_id=batch_id, ctx=ctx)
    except Exception as exc:                                 # noqa: BLE001
        db.finish_run(conn, screen_run, "failed", notes="screen_exception")
        db.finish_run(conn, run_id, "failed", notes="screen_exception")
        stages.append({"stage": "screen", "ok": False, "error": str(exc)[:200]})
        return {"status": "failed", "stage": "screen", "run_id": run_id,
                "detail": str(exc)[:200], "stages": stages}
    try:
        from .cli import _write_freeze
        _write_freeze(cfg, conn, screen_run, as_of)
    except Exception as exc:                                 # noqa: BLE001
        db.finish_run(conn, screen_run, "failed", notes="freeze_failed")
        db.finish_run(conn, run_id, "failed", notes="freeze_failed")
        stages.append({"stage": "freeze", "ok": False, "error": str(exc)[:200]})
        return {"status": "failed", "stage": "freeze", "run_id": run_id,
                "detail": str(exc)[:200], "stages": stages}
    db.finish_run(conn, screen_run, "success")
    # 把当轮 screen_run 挂到 run_context 上：发布门禁只有 screen 的 run_id，
    # 而 run_context 的 run_id 是 daily 的，两者必须显式关联（迁移 0045）。
    # 精确绑定：把本轮 screen_run 挂到本轮快照上，并把三个校验批次一起绑过去。
    # 门禁只有 screen 的 run_id，靠这三条关联才拿得到"这一轮"的证据。
    try:
        runcontext.link_context(conn, ctx.get("context_id"), screen_run)
    except runcontext.ContextError as exc:
        stages.append({"stage": "context_link", "ok": False, "error": str(exc)[:200]})
        say(f"快照绑定失败（不阻断，门禁会拦）：{exc}")
    from .validate import cross as cross_mod_link
    for _kind in ("daily", "cross_sample", "period_return"):
        try:
            cross_mod_link.attach_batch_screen_run(conn, run_id, screen_run, kind=_kind)
        except Exception:                                    # noqa: BLE001
            pass
    stages.append({"stage": "screen", "ok": True, "run_id": screen_run,
                   "universe": result.get("universe"), "formal": result.get("formal"),
                   "locked": result.get("locked_qualified"),
                   "locked_l3": result.get("locked")})
    say(f"筛选：universe={result.get('universe')} formal={result.get('formal')}"
        f" locked={result.get('locked_qualified')}")
    out: dict[str, Any] = {"status": "ok", "nav_date": nav_date, "as_of": as_of,
                           "run_id": screen_run, "screen": result, "stages": stages}
    if skip_publish:
        db.finish_run(conn, run_id, "success")
        return out

    beat()
    # F-30 第二层判定（m07700 §十一）：采集与筛选都已完成，按"发布内容签名"判断
    # 这一轮是否真的改变了发布内容。签名只含净值日/指标日/配置/代码版本/各榜成员，
    # 覆盖率数字不进签名——覆盖率上升但榜单不变时不该再发一个 generation。
    sig = None
    try:
        # D-71：政策版本是发布内容的一部分（覆盖率模式/配额模式/配额目标）。
        # 政策切换必须能产生新 publication，不能被"榜单没变"吞掉。
        sig = publish.signature.compute(
            conn, as_of=as_of, nav_as_of=as_of, metric_as_of=as_of,
            screen_run=screen_run, config_hash=cfg.config_hash,
            code_version=cfg.code_version, business_date=nav_date,
            policy={"coverage_mode": coverage_policy.mode_from_config(cfg),
                    "quota_mode": screen_thresholds.FORMAL_BOARD_QUOTA_MODE,
                    "board_targets": screen_thresholds.FORMAL_BOARD_TARGETS})
        skip_material, sig_info = publish.signature.should_skip(cfg, sig, force=force)
    except Exception as exc:                                 # noqa: BLE001 - 判定失败不阻断发布
        skip_material, sig_info, sig = False, {"reason": "signature_error",
                                               "error": str(exc)[:200]}, None
    if skip_material:
        detail = {"stage": "publish_skip", "ok": True,
                  "reason": sig_info.get("reason"),
                  "signature": sig_info.get("signature"),
                  "previous_generation": sig_info.get("previous_generation"),
                  "nav_as_of": as_of, "board_sizes": (sig or {}).get("board_sizes")}
        stages.append(detail)
        db.finish_run(conn, run_id, "skipped", notes=json.dumps(detail, ensure_ascii=False))
        say("本轮无实质变化，跳过发布（%s）" % sig_info.get("reason"))
        return {"status": "controlled_skip", "run_id": run_id, "nav_date": nav_date,
                "as_of": as_of, "reason": "no_material_change",
                "previous_generation": sig_info.get("previous_generation"),
                "stages": stages}
    stages.append({"stage": "publish_signature", "ok": True,
                   "reason": sig_info.get("reason"),
                   "changed": sig_info.get("changed"),
                   "signature": (sig or {}).get("signature")})

    # P0-3 发布守卫（前）：拿旧批次冒充新发布、screen 未成功、榜单全空都在这里拦下。
    # 门禁（gate）判的是"能不能发"，这里判的是"要发的这份是不是这一轮算出来的"。
    try:
        guard_pre = publish.guard.precheck(conn, cfg, screen_run, as_of=as_of)
    except Exception as exc:                                 # noqa: BLE001
        guard_pre = {"ok": True, "problems": [], "warnings": ["precheck_error: %s" % exc]}
    if not guard_pre["ok"]:
        empty = guard_pre.get("empty") or {}
        notes = "publish_guard_precheck"
        if empty:
            # P1-02：把空榜归因写进 notes 与 stage，看门狗据此区分该修数据还是修代码。
            notes = "publish_guard_precheck:" + str(empty.get("class") or "unknown")
        db.finish_run(conn, run_id, "failed", notes=notes)
        stage_detail: dict[str, Any] = {"stage": "publish_precheck", "ok": False,
                                        "problems": guard_pre["problems"]}
        if empty:
            stage_detail["empty"] = {
                k: empty.get(k) for k in ("class", "detail", "legitimate_empty",
                                          "universe", "base_pass", "formal", "nav_as_of",
                                          "dominant_reasons", "lookahead_rows")
            }
        stages.append(stage_detail)
        return {"status": "failed", "stage": "publish_precheck", "run_id": run_id,
                "detail": "; ".join(guard_pre["problems"])[:200],
                "empty": empty or None, "stages": stages}
    stages.append({"stage": "publish_precheck", "ok": True,
                   "counts": guard_pre.get("counts"),
                   "warnings": guard_pre.get("warnings")})
    for warn in guard_pre.get("warnings") or []:
        say("发布前自检告警：" + warn)

    # P2-5：发布尝试流水。先记 started，成功后补 generation/revision；
    # 失败时把阶段与原因写进去，避免"发布挂了"只剩一句 run.notes。
    attempt_id = publish.attempt.start(conn, run_id, stage="publish")
    try:
        # §七.1 fencing：锁被接管后旧进程不得继续提交发布。
        if lease is not None:
            lease.require()
        # D-71：同日、同净值日、实质内容确实变化 -> 修订发布，记替代关系与原因；
        # 榜单相同、只有采集漂移的那一轮已在上面按签名幂等跳过，走不到这里。
        revision = None
        try:
            prev_pub = conn.execute(
                "SELECT publication_id, generation, nav_as_of FROM publication"
                " ORDER BY generation DESC LIMIT 1").fetchone()
            if (prev_pub is not None
                    and str(prev_pub[2] or "")[:10] == str(as_of)[:10]):
                revision = {"supersedes": prev_pub[0],
                            "reason": publish.signature.revision_reason(
                                sig_info.get("changed") or [])}
        except Exception as exc:                             # noqa: BLE001
            stages.append({"stage": "publish_revision_probe", "ok": False,
                           "error": str(exc)[:200]})
        built = publish.build(conn, cfg, screen_run)
        committed = publish.commit(cfg, built, screen_run, conn,
                                   guard=(lease.check if lease is not None else None),
                                   revision=revision)
        picks = [dict(r) for r in conn.execute(
            "SELECT p.fcode, p.board, p.rank, p.formal_score, p.confidence, d.style_code"
            " FROM screen_pick p LEFT JOIN screen_decision d ON d.run_id=p.run_id AND d.fcode=p.fcode"
            " WHERE p.run_id=?", (screen_run,))]
        # 跟踪榜按“已实现净值日”记账，而不是墙钟日：早盘发布时 business_date 是今天、
        # nav_as_of 还是昨天，用今天会把尚未实现的行情提前记进 first_seen_date，
        # 也会让同日修正报告因 nav_as_of 更旧而被 tracker 拒绝。
        trk = tracker.update_after_publish(conn, built["revision_id"], as_of, screen_run,
                                           picks, generation=committed["generation"])
    except Exception as exc:                                 # noqa: BLE001
        publish.attempt.finish(conn, attempt_id, "failed", stage="publish",
                               detail=str(exc))
        db.finish_run(conn, run_id, "failed", notes="publish_exception")
        stages.append({"stage": "publish", "ok": False, "error": str(exc)[:200]})
        return {"status": "failed", "stage": "publish", "run_id": run_id,
                "detail": str(exc)[:200], "stages": stages}
    publish.attempt.finish(conn, attempt_id, "committed",
                           generation=committed["generation"],
                           revision_id=built["revision_id"])
    if sig is not None:
        # 发布成功才更新基线：失败轮不得让下一轮误判"无变化"。
        try:
            publish.signature.save(cfg, generation=committed["generation"],
                                   signature=sig, run_id=run_id)
        except Exception as exc:                             # noqa: BLE001
            stages.append({"stage": "publish_signature_save", "ok": False,
                           "error": str(exc)[:200]})
    stages.append({"stage": "publish", "ok": True, "generation": committed["generation"],
                   "publication_id": built["revision_id"], "tracker": trk,
                   "revision": committed.get("revision")})
    # P0-3 发布守卫（后）：回读指针与 validated.json，核对"发出去的 == 库里的"。
    # 不一致时报告已经切过去了，回滚比重建更危险，所以只把 run 标 failed 让看门狗与
    # /health/daily 立刻报警，不做自动回滚。
    try:
        guard_post = publish.guard.verify_committed(
            conn, cfg, screen_run, revision_id=built["revision_id"])
    except Exception as exc:                                 # noqa: BLE001
        guard_post = {"ok": False, "problems": ["verify_error: %s" % exc]}
    stages.append({"stage": "publish_verify", "ok": bool(guard_post.get("ok")),
                   "pointer_kind": guard_post.get("pointer_kind"),
                   "generation": guard_post.get("generation"),
                   "problems": guard_post.get("problems")})
    if not guard_post.get("ok"):
        db.finish_run(conn, run_id, "failed", notes="publish_guard_verify")
        return {"status": "failed", "stage": "publish_verify", "run_id": run_id,
                "detail": "; ".join(guard_post.get("problems") or [])[:200],
                "stages": stages}
    db.finish_run(conn, run_id, "success")
    out.update({"generation": committed["generation"],
                "publication_id": built["revision_id"], "tracker": trk,
                "elapsed_s": round(time.monotonic() - started, 1)})
    say(f"发布 generation {committed['generation']}（{built['revision_id'][:12]}），"
        f"跟踪：新增 {trk.get('entered')} 保持 {trk.get('held')} 退出 {trk.get('exited')}"
        + (f"，替换同日快照 {len(trk.get('superseded') or [])} 份" if trk.get("superseded") else ""))

    # P1-5：维护采集按到期触发（持仓/规模季度，档案/费率/经理月度）。
    # 放在发布之后：它更新的是下一轮筛选/风险门的事实，不应回滚已发布报告；
    # 失败只记 stage，不阻断 forward/shadow。
    try:
        mt = maintenance.run(cfg, conn, verbose=verbose)
        stages.append({"stage": "maintenance", "ok": bool(mt.get("ok")),
                       "status": mt.get("status"), "tasks": mt.get("tasks"),
                       "codes": mt.get("codes")})
        if mt.get("status") != "not_due":
            say(f"维护采集：{mt.get('status')}，目标 {mt.get('codes')} 只，"
                f"任务 {','.join(mt.get('tasks', {}).keys()) or '无'}")
    except Exception as exc:                                 # noqa: BLE001
        stages.append({"stage": "maintenance", "ok": False, "error": str(exc)[:200]})
        say(f"维护采集失败（不阻断）：{exc}")

    # F-10：raw 证据巡检 + 有限重取。只在缺失时才动，且新响应走新身份，
    # 不改写旧 sha；失败只记 stage。
    try:
        from .audit import raw_evidence
        scanned = raw_evidence.scan(conn, cfg, limit=int(cfg.get("collect", "raw_gap_limit", default=500)))
        refetched = {"attempted": 0, "ok": 0, "failed": 0}
        if scanned.get("missing"):
            refetched = raw_evidence.refetch_missing(
                conn, cfg, run_id, limit=int(cfg.get("collect", "raw_refetch_limit", default=20)))
        stages.append({"stage": "raw_evidence", "ok": True,
                       "scanned": scanned.get("scanned"),
                       "missing": (scanned.get("counts") or {}).get("missing", 0),
                       "external": (scanned.get("counts") or {}).get("external_file", 0),
                       "refetched": refetched})
        if refetched.get("attempted"):
            say(f"raw 证据补取：尝试 {refetched['attempted']}，成功 {refetched['ok']}，"
                f"失败 {refetched['failed']}")
    except Exception as exc:                                 # noqa: BLE001
        stages.append({"stage": "raw_evidence", "ok": False, "error": str(exc)[:200]})
        say(f"raw 证据巡检失败（不阻断）：{exc}")

    # 生命周期公告按月增量：清盘/合并是“是否可投资”的事实，必须定期刷新；
    # 失败只记 stage，不影响已发布报告。
    _maybe_collect_lifecycle(conn, fetcher, today=db.today_cn(), stages=stages)

    # §15 前瞻：发布成功后冻结 cohort（正式 vs 同风格对照 vs 风险匹配对照）。
    # 新 cohort 当天必然 not_ready；**老 cohort 必须每次日更重新评估**，否则永远不成熟（F-67）。
    try:
        from . import forward as forward_mod
        co = forward_mod.create_cohort(conn, cfg, screen_run, business_date=as_of,
                                       publication_id=built["revision_id"], source="live")
        # §8：本轮用哪一版输入算的，必须落进修订台账。这里能拿到的真实版本就是本次
        # publication_id；它同时是 cohort 的冻结依据，语义一致。
        version = built["revision_id"]
        ev_new = forward_mod.evaluate(conn, cfg, cohort_id=co.get("cohort_id"),
                                      inputs_version=version, reason="cohort_freeze")
        ev_due = forward_mod.evaluate(conn, cfg, due_only=True,
                                      inputs_version=version, reason="due_only_refresh")
        stages.append({"stage": "forward", "ok": True, "cohort": co.get("cohort_id"),
                       "members": co.get("members"), "matured": ev_new.get("matured"),
                       "not_ready": ev_new.get("not_ready"),
                       "refresh_matured": ev_due.get("matured"),
                       "refresh_not_ready": ev_due.get("not_ready"),
                       "refresh_unverifiable": ev_due.get("unverifiable"),
                       "refresh_skipped": ev_due.get("skipped"),
                       "refresh_revisions": ev_due.get("revisions"),
                       "refresh_unchanged": ev_due.get("unchanged"),
                       "refresh_trail_missing": ev_due.get("trail_missing")})
        say(f"前瞻 cohort {co.get('cohort_id')}：成员 {co.get('members')} 只；"
            f"历史 cohort 刷新——新成熟 {ev_due.get('matured')} 条、"
            f"未到期 {ev_due.get('not_ready')} 条、不可验证 {ev_due.get('unverifiable')} 条、"
            f"留痕 {ev_due.get('revisions')} 条（同值未变 {ev_due.get('unchanged')} 条）")
    except Exception as exc:                                 # noqa: BLE001
        stages.append({"stage": "forward", "ok": False, "error": str(exc)[:200]})
        say(f"前瞻 cohort 建立失败（不阻断）：{exc}")

    # v9 同池影子排序：只读复算，不改变发布；每日留一份 core10/core50 差异。
    shadow_result = None
    try:
        from .screen import shadow_rank
        shadow_result = shadow_rank.run(conn, cfg, screen_run)
        meta = shadow_result["meta"]
        stages.append({"stage": "shadow_rank", "ok": True,
                       "core10_overlap": meta["core10"]["overlap"],
                       "core50_overlap": meta["core50"]["overlap"]})
        say(f"v9 shadow：core10 重叠 {meta['core10']['overlap']}/10，"
            f"core50 重叠 {meta['core50']['overlap']}/50")
    except Exception as exc:                                 # noqa: BLE001
        stages.append({"stage": "shadow_rank", "ok": False, "error": str(exc)[:200]})
        say(f"v9 shadow 失败（不阻断）：{exc}")

    # 影子前瞻：与正式 forward_* 分表，只观察同池 v9/v10 的 core10/core50。
    try:
        from . import shadow_forward
        sf = shadow_forward.record(conn, cfg, screen_run, shadow=shadow_result,
                                   publication_id=built["revision_id"], business_date=as_of)
        se = shadow_forward.evaluate(conn, cfg, cohort_id=sf["cohort_id"])
        stages.append({"stage": "shadow_forward", "ok": True,
                       "cohort": sf["cohort_id"], "members": sf["members"],
                       "matured": se.get("matured"), "not_ready": se.get("not_ready")})
        say(f"影子前瞻 cohort {sf['cohort_id']}：成员 {sf['members']} 条，"
            f"已到期 {se.get('matured')} 条，未到期 {se.get('not_ready')} 条")
    except Exception as exc:                                 # noqa: BLE001
        stages.append({"stage": "shadow_forward", "ok": False, "error": str(exc)[:200]})
        say(f"影子前瞻失败（不阻断）：{exc}")

    # SQLite 规划器统计信息收尾；很轻，不做 VACUUM（重写 8GB 库必须人工低峰执行）。
    try:
        from . import db_maint
        db_maint.optimize(conn)
        stages.append({"stage": "db_optimize", "ok": True})
    except Exception as exc:                                 # noqa: BLE001
        stages.append({"stage": "db_optimize", "ok": False, "error": str(exc)[:200]})
        say(f"SQLite optimize 失败（不阻断）：{exc}")
    return out


def main(cfg=None, conn=None, **kw) -> dict[str, Any]:
    from . import config as config_mod
    cfg = cfg or config_mod.load_config()
    conn = conn or db.connect(cfg)
    # F-80：日更/定时任务不做隐式迁移。有新迁移就停下来，等维护窗口显式执行；
    # 自动迁移在 2026-12-10 16:19 已经把 0056–0058 迁到过没有备份的生产库上。
    from . import guards
    guards.assert_no_auto_migrate()
    guards.assert_migrations_applied(conn, cfg)
    return run(cfg, conn, **kw)
