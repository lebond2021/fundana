"""榜单元数据（F-49）：把每个榜的业务目标、风险定位、持有期与排序键写清楚。

为什么需要：生产 gen96 的八个榜里，stable 与 core 的成员重合 31/56
（Jaccard 0.492），两者又都用 rank_score 排序——用户看到两个榜却说不清
"为什么这只在 core 不在 stable"。这不是靠调权重能解决的，先把每个榜
承诺什么、用什么池、按什么排、父子关系是什么写成可读契约，再谈优化。

本模块只读、纯声明，不参与排序，也不改任何榜单成员。
"""
from __future__ import annotations

from typing import Any

from .screen import thresholds as T

# objective: 这个榜回答什么问题
# horizon:   建议持有期（天），None 表示不构成持有建议
# pool:      成员来自哪一层
# sort:      实际排序键（与 screen/engine._rank 保持一致）
# parent:    语义上的父榜（子榜是父榜的子集时填写）
BOARDS: list[dict[str, Any]] = [
    {
        "board": T.BOARD_STABLE,
        "label": "稳健榜",
        "objective": "在同类中筛出风险调整后收益稳定、回撤可控、可长期持有的债基",
        "risk_position": "中低风险，纯债/一级债为主",
        "horizon_days": 365,
        "pool": "L1–L9 正式候选（buyable）",
        "sort": "rank_score",
        "parent": None,
        "evidence_level": "LEVEL_1_RESEARCH",
        "note": "与 core 共用 rank_score，差别只在 company_cap / 家族折叠，"
                "重合度高属设计结果而非缺陷",
    },
    {
        "board": T.BOARD_ENHANCED,
        "label": "增强榜",
        "objective": "在可控额外风险下获取高于纯债的收益（二级债/可转债敞口）",
        "risk_position": "中风险，含权益或转债敞口",
        "horizon_days": 365,
        "pool": "enhanced_admission 通过者（严格准入）",
        "sort": "formal_score",
        "parent": None,
        "evidence_level": "LEVEL_1_RESEARCH",
        "note": "生产 gen96 为空是数据/准入口径结果，不是链路失败",
    },
    {
        "board": T.BOARD_CORE,
        "label": "核心榜",
        "objective": "跨风格精选，单一基金质量优先，作为组合的核心持仓候选",
        "risk_position": "中低风险，跨风格分散",
        "horizon_days": 365,
        "pool": "正式候选跨风格精选（target_max）",
        "sort": "rank_score",
        "parent": T.BOARD_STABLE,
        "evidence_level": "LEVEL_1_RESEARCH",
        "note": "core ⊄ stable：stable 另有 company_cap=2 与家族折叠；"
                "父子关系是语义上的，不是集合包含",
    },
    {
        "board": T.BOARD_CORE10,
        "label": "核心10",
        "objective": "在 core 内做相关性去重，给出分散化更好的小组合",
        "risk_position": "中低风险，低相关组合",
        "horizon_days": 365,
        "pool": "core 成员（日收益序列完整者）",
        "sort": "rank_score（含相关性剔除）",
        "parent": T.BOARD_CORE,
        "evidence_level": "LEVEL_1_RESEARCH",
        "note": "组合层分散化与单基金质量是两个目标；有效 bet 数 1.716 只说明"
                "组合相关性偏高，不构成单只基金质量不足的证据",
    },
    {
        "board": T.BOARD_LONG,
        "label": "长期榜",
        "objective": "3 年完整 + 5 年覆盖达标的长期持有候选",
        "risk_position": "中低风险，长周期",
        "horizon_days": 1095,
        "pool": "3y 完整、5y 覆盖 >= 阈值者",
        "sort": "long_score",
        "parent": None,
        "evidence_level": "LEVEL_1_RESEARCH",
        "note": "gen96 为空：1825 窗口此前未进日快照（F-57），已由 0057 修复，"
                "重算后应恢复",
    },
    {
        "board": T.BOARD_WATCH,
        "label": "观察榜",
        "objective": "质量合格但当期买不到（限购/暂停申购/封闭）",
        "risk_position": "同稳健榜",
        "horizon_days": None,
        "pool": "L2 质量合格者",
        "sort": "formal_score",
        "parent": None,
        "evidence_level": "LEVEL_1_RESEARCH",
        "note": "不是推荐榜，用于解释'为什么它没进正式榜'",
    },
    {
        "board": T.BOARD_LOCKED,
        "label": "受限榜",
        "objective": "质量合格但持有期受限（定开/持有期债基）",
        "risk_position": "同稳健榜",
        "horizon_days": None,
        "pool": "L3 质量合格者",
        "sort": "formal_score",
        "parent": None,
        "evidence_level": "LEVEL_1_RESEARCH",
        "note": "持有期来自 fees/model.py holding_days，不由入榜次数推算",
    },
    {
        "board": T.BOARD_ROOKIE,
        "label": "新锐榜",
        "objective": "历史 1–3 年、缺 3 年窗口但短中期表现稳定的新基金",
        "risk_position": "中低风险，样本较短",
        "horizon_days": 180,
        "pool": "成立 1–3 年且通过短中期门槛者",
        "sort": "rank_score",
        "parent": None,
        "evidence_level": "LEVEL_1_RESEARCH",
        "note": "短样本，不确定性高，明确标注为观察性质",
    },
]


def catalog(board: str | None = None) -> dict[str, Any] | list[dict[str, Any]]:
    """返回榜单契约；指定 board 时返回单条，未知 board 返回空 dict。"""
    if board:
        for row in BOARDS:
            if row["board"] == board:
                return dict(row)
        return {}
    return [dict(r) for r in BOARDS]


def labels() -> dict[str, str]:
    return {r["board"]: r["label"] for r in BOARDS}
