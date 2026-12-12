"""技术与业务健康的分层判据（Stage 6.15 §7.1 / F-96）。

背景：2026-12-11 21:30 那一轮采集其实已经完成，只是当日覆盖不满足发布资格，
旧实现把它记成 failed 并把 exit=1 写进调度器心跳；`effective_last_exit()` 只认
"后续出现 success 才覆盖旧失败"，于是容器 healthcheck 长期 unhealthy，把
"门禁在正常拦截"误报成"调度器挂了"。

反过来也不能把所有 skipped 都当健康：锁竞争、主源失败、日期冲突、真实异常
必须继续算技术故障，否则真正的故障会被"受控跳过"吞掉。这里只做**分类**，
不做任何记账修改——历史 failed/exit1/心跳时间原样保留，评估结论另存。
"""
from __future__ import annotations

import json
from typing import Any

SUCCESS = "success"
CONTROLLED_SKIP = "controlled_skip"
BUSY = "busy"
# 进行中：本轮未结束，健康判据里既不算故障也不算阻断窗口
PENDING = "pending"
FAILED = "failed"

# 成功状态（日更、门禁、发布各自用了不同的词）
SUCCESS_STATUSES = frozenset({"ok", "success", "done", "committed"})

# 合法受控跳过：采集已完成或本来就没有新数据，不是程序故障。
CONTROLLED_STATUSES = frozenset({"skipped", "controlled_skip", "deferred_pending_disclosure"})
CONTROLLED_REASONS = frozenset({
    "coverage_below_publish_threshold",   # 覆盖门禁正常拦截
    "no_new_effective_date",             # 没有更晚的有效净值日
    "pending_disclosure",                # 等供应商披露
    "no_pending_publication",            # 已是最新，无需发布
    "skip_publish",                      # 人工 --skip-publish
    "policy_blocked",                    # 覆盖政策阻断（业务口径）
})

# 本轮仍在跑：没有结论，既不是成功也不是故障（每轮 07:30/22:50 都有几分钟处于此态，
# 2026-12-12 12:58 生产实测：catch-up daily 在跑时技术健康被误判为 failed）。
PENDING_STATUSES = frozenset({"running", "started", "in_progress", "queued"})

# 并发竞争：既不是成功也不是故障，单独一类，健康判据里算"忙碌"。
BUSY_STATUSES = frozenset({"locked_out", "busy"})
BUSY_REASONS = frozenset({"lock_held"})

# 仍算技术异常的状态
FAILED_STATUSES = frozenset({"failed", "aborted", "error"})

# 明确是"日期冲突/数据异常"而非"披露等待"的原因码：必须继续报故障。
ANOMALY_REASONS = frozenset({
    "date_conflict",
    "generation_state_mismatch",
    "source_failure",
})

# 历史记账误判的评估规则（只评估，不改历史）：
# 2026-12-11 21:30 那轮采集已完成（8,111 只有净值、effective_date=12-11），
# 只是覆盖证据不合格、又没有可等待的披露，于是落进 no_effective_nav_date 分支
# 被记成 failed。这类"门禁拦截被记成程序失败"要能被识别出来，同时把原始
# status/时间/exit 原样留在库里。
MISRECORD_REASON = "no_effective_nav_date"


def assess_gate_misrecord(notes: Any) -> dict[str, Any] | None:
    """识别"采集完成但门禁拦截"被记成 failed 的历史轮次；不修改任何记录。"""
    d = parse_notes(notes)
    if str(d.get("reason") or "") != MISRECORD_REASON:
        return None
    by_date = d.get("by_date") or []
    first = by_date[0] if by_date and isinstance(by_date[0], dict) else {}
    funds = first.get("funds")
    universe = d.get("universe")
    if not funds or not universe:
        return None
    cov = first.get("coverage_pct")
    min_cov = d.get("min_coverage_pct")
    eff = d.get("effective_coverage_pct")
    return {
        "assessed_outcome": CONTROLLED_SKIP,
        "evaluation": ("采集已完成（%s/%s 只有净值，有效日 %s，全量覆盖 %s%%，"
                       "可发布口径 %s%%），本轮是发布资格门禁拦截，"
                       "旧记账 failed 属记账口径错误；历史记录不改。"
                       % (funds, universe, d.get("effective_date") or "?",
                          cov if cov is not None else "?",
                          eff if eff is not None else "?")),
        "gate_blocked": True,
        "min_coverage_pct": min_cov,
        "coverage_pct": cov,
        "effective_coverage_pct": eff,
        "blocked_by": [str(b) for b in ([d.get("blocked_by")]
                                        if isinstance(d.get("blocked_by"), str)
                                        else (d.get("blocked_by") or [])) if b],
    }

LABELS = {
    SUCCESS: "成功",
    CONTROLLED_SKIP: "受控跳过（门禁/无新数据）",
    BUSY: "并发占用（另一轮在跑）",
    PENDING: "进行中（本轮尚未结束）",
    FAILED: "技术异常",
}


def parse_notes(text: Any) -> dict[str, Any]:
    """run.notes / 调度器输出里的 JSON 详情；解析失败返回空 dict。"""
    if isinstance(text, dict):
        return text
    if not text or not isinstance(text, str):
        return {}
    body = text.strip()
    if not body.startswith("{"):
        return {}
    try:
        out = json.loads(body)
    except (ValueError, TypeError):
        return {}
    return out if isinstance(out, dict) else {}


def classify(status: Any, *, reason: Any = None, blocked_by: Any = None,
             notes: Any = None) -> dict[str, Any]:
    """把一次日更/发布结果分成 success / controlled_skip / busy / failed。

    返回 {"outcome", "status", "reason", "blocked_by", "label"}，不修改输入。
    """
    notes_d = parse_notes(notes)
    status_s = str(status or "").strip().lower()
    reason_s = str(reason or notes_d.get("reason") or notes_d.get("detail") or "").strip()
    blocked = blocked_by if blocked_by is not None else notes_d.get("blocked_by")
    if isinstance(blocked, str):
        blocked = [blocked]
    blocked = [str(b) for b in (blocked or []) if b]

    if status_s in SUCCESS_STATUSES:
        outcome = SUCCESS
    elif status_s in PENDING_STATUSES:
        outcome = PENDING
    elif status_s in BUSY_STATUSES or reason_s in BUSY_REASONS:
        outcome = BUSY
    elif status_s in CONTROLLED_STATUSES or reason_s in CONTROLLED_REASONS:
        # 状态是 skipped 但原因是"日期冲突/证据缺失"这类真实异常时，仍算故障。
        outcome = FAILED if reason_s in ANOMALY_REASONS else CONTROLLED_SKIP
    elif status_s in FAILED_STATUSES or not status_s:
        outcome = FAILED
    else:
        outcome = FAILED
    evaluated = None
    if outcome == FAILED and reason_s == MISRECORD_REASON:
        # 只评估、不改历史：原始 status 仍原样返回在 legacy_status 里。
        evaluated = assess_gate_misrecord(notes_d)
        if evaluated:
            outcome = CONTROLLED_SKIP
    # 有 blocked_by 但没有任何原因码：门禁拦截本身是受控跳过（业务口径）
    if outcome == FAILED and blocked and reason_s not in ANOMALY_REASONS:
        outcome = CONTROLLED_SKIP
    return {"outcome": outcome, "status": status_s or None,
            "legacy_status": status_s or None,
            "reason": reason_s or None, "blocked_by": blocked,
            "evaluated": evaluated is not None,
            "evaluation": (evaluated or {}).get("evaluation"),
            "label": LABELS.get(outcome, outcome)}


def from_run_row(row: Any) -> dict[str, Any]:
    """从 run 表一行（sqlite3.Row 或 dict）算分类。"""
    def _get(key: str) -> Any:
        try:
            return row[key]
        except (IndexError, KeyError, TypeError):
            try:
                return row.get(key)  # type: ignore[union-attr]
            except AttributeError:
                return None

    return classify(_get("status"), notes=_get("notes"))


def technical_fail(outcome: dict[str, Any]) -> bool:
    """只有 failed 才是技术故障；受控跳过、并发占用与进行中都不改健康。"""
    return outcome.get("outcome") == FAILED


def is_blocking(outcome: dict[str, Any]) -> bool:
    """是否计入"业务阻断连续窗口"：受控跳过算，并发占用与成功不算。"""
    return outcome.get("outcome") == CONTROLLED_SKIP
