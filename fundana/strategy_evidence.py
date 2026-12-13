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

# 研究期统计（Stage 6.9 §11/§12：区分"断言值"与"计算值"）
#
# 为什么要把两类数字分开
# ----------------------
# 这里的 rank_ic 0.3722 等数字是**历史报告里的断言值**，不是本进程从库里算出来的，
# 也没有保留当时的输入版本与试验次数。Stage 6.9 用 fund_metric_snapshot 的 12 个季末
# 快照重建了同口径的季度队列（audit/2026-12-api-audit/stage69/study_cohort.py），
# 得到 rank IC 均值 -0.019、95% CI [-0.098, +0.057]（含 0），与断言值方向相反。
# 因此：断言值保留但必须带 source 标注；计算值单独给 computed 段，且只在有成熟
# 前瞻数据时才算——没有就如实 null，不许拿旧常量冒充当前结论。
RESEARCH = {
    "rank_ic": 0.3722,
    "rank_ic_ci": None,                 # 未计算置信区间，不能当显著
    "forward_cohorts": 12,              # 季度队列
    "forward_rank_annual_ic": 0.011,
    "forward_rank_mdd_ic": -0.025,
    "dsr": None,
    "n_trials_declared": None,          # 历史尝试次数无法准确统计，必须如实记 null
    "provenance": "asserted",
    "provenance_note": ("历史报告断言值，非本进程计算；输入版本与试验次数不可追溯。"
                        "Stage 6.9 季度队列重建得到 rank IC -0.019（CI 含 0），"
                        "见 computed 段与 audit_report §11。"),
}

# Stage 6.9 季度队列重建结果（12 个季末快照，180 天前向，10 个队列有完整前向）
COHORT_REBUILD = {
    "cohorts_total": 12,
    "cohorts_with_fwd180": 10,
    "rank_ic_fwd180_mean": -0.0190,
    "rank_ic_fwd180_ci95": [-0.0983, 0.0566],
    "rank_ic_fwd90_mean": -0.0189,
    "v11_proxy_fwd180_mean": 0.0143,
    "ew_all_fwd180_mean": 0.0146,
    "hit_vs_ew_median": 0.576,
    "mdd_monthly_v11": -0.00095,
    "mdd_monthly_ew": -0.00240,
    "source": "audit/2026-12-api-audit/stage69/study_cohort.py",
    "provenance": "recomputed_from_pit_snapshots",
    "limits": ("特征取自季末 PIT 快照（不代表当时可见）；风格与费率为当前值；"
               "v11 代理缺 consistency 维度；组合回撤为月度采样，低估真实回撤。"),
}

LIMITATIONS = (
    "综合评分未经 IC 置信区间与 DSR 验收，当前不具备已证实的预测能力",
    "季度队列重建仅 10 个队列有完整 180 天前向，持有期相互重叠，不能按独立样本计算显著性",
    "尚无成熟前瞻 cohort（成熟后才可用真实后续净值评价）",
    "断言的 rank_ic 0.3722 未被复现：重建口径 rank IC -0.019，95% CI 含 0，方向相反",
    "收益口径存在差异：价格代理序列不进入正式分位与榜单",
    "同一基金多个份额可能同时入榜，代表份额与费率差异需人工确认",
    "费率、申赎限制与持有成本为近似口径，不构成实际交易成本承诺",
)

DISCLAIMER = ("本榜单为研究/观察性质，用于缩小人工研究范围，不构成投资建议，"
              "不承诺未来收益。")


def _matured(conn) -> int:
    """成熟**观测行**数（每只基金×每个持有期一行），不是 cohort 数。

    F-111 附带修正：旧字段把行数写成 `matured_cohorts`，验收线
    `min_matured_cohorts=2` 因此永远对不上真实队列数——一个 cohort 里 200 只基金
    成熟就等于 200"个 cohort"，语义被放大 200 倍。行数与队列数必须分别给。
    """
    try:
        return int(conn.execute(
            "SELECT COUNT(*) AS n FROM forward_observation WHERE status='matured'"
        ).fetchone()["n"])
    except Exception:                                     # noqa: BLE001 - 只读展示
        return 0


def _matured_cohorts(conn) -> int:
    """真正成熟的 cohort 个数（distinct cohort_id），验收线用的就是这个。"""
    try:
        return int(conn.execute(
            "SELECT COUNT(DISTINCT cohort_id) AS n FROM forward_observation"
            " WHERE status='matured'").fetchone()["n"])
    except Exception:                                     # noqa: BLE001
        return 0


def _total_obs(conn) -> int:
    try:
        return int(conn.execute("SELECT COUNT(*) AS n FROM forward_observation").fetchone()["n"])
    except Exception:                                     # noqa: BLE001
        return 0


def evidence_level(conn) -> str:
    """按"有没有足够成熟前瞻队列"给等级；不因为工程通过就升到 VALIDATED。

    F-111：等级门限必须与验收线同源。旧实现只要存在 1 个成熟队列就给 LEVEL_2，
    而验收线 `ACCEPTANCE["min_matured_cohorts"]` 是 2——同一条数据在两个地方
    给出两个结论。现在统一用验收线：不足 2 个成熟队列仍是 LEVEL_1（只有研究期统计）。
    """
    need = int(ACCEPTANCE["min_matured_cohorts"])
    if _matured_cohorts(conn) < need:
        return LEVEL_1
    return LEVEL_2


def snapshot(conn, *, formula_contract: str | None = None,
             screen_contract: str | None = None) -> dict[str, Any]:
    """当前策略的证据快照（只读）。research_only 由证据等级决定，不可配置。"""
    level = evidence_level(conn)
    matured = _matured(conn)
    matured_cohorts = _matured_cohorts(conn)
    total = _total_obs(conn)
    research_only = level != LEVEL_3
    return {
        "evidence_level": level,
        "research_only": research_only,
        "strategy_version": screen_contract or screen_thresholds.SCREEN_CONTRACT,
        "formula_contract": formula_contract,
        "verdict": ("INSUFFICIENT" if research_only else "VALIDATED"),
        "acceptance": dict(ACCEPTANCE),
        "research": {**RESEARCH, "matured_cohorts": matured_cohorts,
                     "matured_observations": matured,
                     "total_observations": total,
                     "note": ("matured_cohorts 是 distinct cohort_id 的个数"
                              "（验收线 min_matured_cohorts 用它）；"
                              "matured_observations 是成熟观测行数（基金×持有期），"
                              "两者不可互换")},
        "computed": {
            "rank_ic_fwd180_mean": COHORT_REBUILD["rank_ic_fwd180_mean"],
            "rank_ic_fwd180_ci95": COHORT_REBUILD["rank_ic_fwd180_ci95"],
            "cohorts_with_fwd180": COHORT_REBUILD["cohorts_with_fwd180"],
            "provenance": COHORT_REBUILD["provenance"],
            "source": COHORT_REBUILD["source"],
            "limits": COHORT_REBUILD["limits"],
        },
        "limitations": list(LIMITATIONS),
        "disclaimer": DISCLAIMER,
        "explain": ("工程发布有效（数据、指标、发布链路）与研究有效（样本外预测能力）"
                    "分开验收；本对象只描述后者。"),
    }
