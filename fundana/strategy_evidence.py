"""策略证据（Stage 6.8 F-50）：把"工程发布有效"与"投资研究有效"分开给用户看。

为什么必须有这个模块
--------------------
发布链路通过门禁只证明"数据与产物是完整的"，不证明"按这个评分选出来的基金未来
表现更好"。仓库里现有的真实研究结论是：

    * 横截面 rank IC 0.3722，但**没有置信区间**；
    * 12 个季度队列的前瞻：rank -> 年化收益 IC +0.011、rank -> MDD IC -0.025；
    * DSR 为 null（试验次数口径无法自证）；
    * 成熟前瞻 cohort 0 条（全部 LEVEL_1 观察期）。

结论只能是"研究/观察"，不能对外宣称已验证的预测能力。以前这些只写在报告与
gate 的 dsr_skill_check(warn) 里，用户看到的榜单没有任何标识——本模块就是补上
这个标识，并把数字随响应一起输出，避免"后台知道、前台装不知道"。

设计约束
--------
1) 只读、纯展示：不改榜单成员、不改排序、不写库。
2) 版本化：策略版本取屏幕契约，公式版本取指标契约；两者任一变化都会让
   evidence 的 strategy_version/formula_contract 变化，历史归档不被改写。
3) 数字要能复核：验收线、样本量、成熟 cohort 数、IC 值全部来自代码常量或库内
   真实计数，不在响应里临时算一个好看的数字。
"""
from __future__ import annotations

from typing import Any

from .screen import thresholds as screen_thresholds

# 证据等级：LEVEL_0 = 未做任何样本外检验；LEVEL_1 = 仅有研究期统计，无成熟前瞻；
# LEVEL_2 = 有成熟前瞻但未过验收线；LEVEL_3 = 通过验收线（IC CI 下界>0 且 DSR>=0.95）。
LEVEL_0 = "LEVEL_0_UNTESTED"
LEVEL_1 = "LEVEL_1_RESEARCH"
LEVEL_2 = "LEVEL_2_FORWARD_INSUFFICIENT"
LEVEL_3 = "LEVEL_3_VALIDATED"

# 验收线（与审计报告 §七、DSR 模块保持一致，改这里等于改产品承诺，必须走评审）
ACCEPTANCE = {
    "rank_ic_ci_lower_gt": 0.0,
    "dsr_min": 0.95,
    "min_matured_cohorts": 2,
}

# 研究期统计（来源：audit/reports/current/audit_report.md 的策略有效性章节）
RESEARCH = {
    "rank_ic": 0.3722,
    "rank_ic_ci": None,                 # 未计算置信区间，不能当显著
    "forward_cohorts": 12,              # 季度队列
    "forward_rank_annual_ic": 0.011,
    "forward_rank_mdd_ic": -0.025,
    "dsr": None,
    "n_trials_declared": None,          # 历史尝试次数无法准确统计，必须如实记 null
}

LIMITATIONS = (
    "综合评分未经 IC 置信区间与 DSR 验收，当前不具备已证实的预测能力",
    "前瞻样本为 12 个季度队列，持有期相互重叠，不能按独立样本计算显著性",
    "尚无成熟前瞻 cohort（成熟后才可用真实后续净值评价）",
    "收益口径存在差异：价格代理序列不进入正式分位与榜单",
    "同一基金多个份额可能同时入榜，代表份额与费率差异需人工确认",
    "费率、申赎限制与持有成本为近似口径，不构成实际交易成本承诺",
)

DISCLAIMER = ("本榜单为研究/观察性质，用于缩小人工研究范围，不构成投资建议，"
              "不承诺未来收益。")


def _matured(conn) -> int:
    try:
        return int(conn.execute(
            "SELECT COUNT(*) AS n FROM forward_observation WHERE status='matured'"
        ).fetchone()["n"])
    except Exception:                                     # noqa: BLE001 - 只读展示
        return 0


def _total_obs(conn) -> int:
    try:
        return int(conn.execute("SELECT COUNT(*) AS n FROM forward_observation").fetchone()["n"])
    except Exception:                                     # noqa: BLE001
        return 0


def evidence_level(conn) -> str:
    """按"有没有成熟前瞻"给等级；不因为工程通过就升到 VALIDATED。"""
    matured = _matured(conn)
    if matured <= 0:
        return LEVEL_1
    return LEVEL_2


def snapshot(conn, *, formula_contract: str | None = None,
             screen_contract: str | None = None) -> dict[str, Any]:
    """当前策略的证据快照（只读）。research_only 由证据等级决定，不可配置。"""
    level = evidence_level(conn)
    matured = _matured(conn)
    total = _total_obs(conn)
    research_only = level != LEVEL_3
    return {
        "evidence_level": level,
        "research_only": research_only,
        "strategy_version": screen_contract or screen_thresholds.SCREEN_CONTRACT,
        "formula_contract": formula_contract,
        "verdict": ("INSUFFICIENT" if research_only else "VALIDATED"),
        "acceptance": dict(ACCEPTANCE),
        "research": {**RESEARCH, "matured_cohorts": matured, "total_observations": total},
        "limitations": list(LIMITATIONS),
        "disclaimer": DISCLAIMER,
        "explain": ("工程发布有效（数据、指标、发布链路）与研究有效（样本外预测能力）"
                    "分开验收；本对象只描述后者。"),
    }
