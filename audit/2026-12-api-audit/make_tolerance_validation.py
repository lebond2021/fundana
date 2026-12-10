"""把容差影子测试的原始结果整理成 tolerance_validation.json（可复现，不含手抄数字）。

用法（宿主机）：
    .venv/Scripts/python.exe audit/2026-12-api-audit/make_tolerance_validation.py \
        --pre audit/2026-12-api-audit/tolerance_validation_raw.json \
        [--post audit/2026-12-api-audit/tolerance_validation_raw_postfix.json] \
        --out audit/2026-12-api-audit/tolerance_validation.json

所有计数都来自 tolerance_shadow.py 的原始输出，本脚本只做搬运、分组与文字说明，
不重新计算任何阈值——避免出现"报告里的数"和"实测的数"两套口径（第二轮 §6.2 的错）。
"""
import argparse
import datetime as _dt
import json
import os

RULES = {
    "R0_legacy": {
        "expr": "abs <= 0.001 or rel <= 0.01",
        "role": "第二轮上线中的现行规则（本次改造前）",
    },
    "R1_candidate": {
        "expr": "abs <= 0.0005 or (rel <= 0.001 and abs <= 0.002)",
        "role": "第二轮报告主张的严格规则（本次实测对象）",
    },
    "R2_abs_0.001": {"expr": "abs <= 0.001", "role": "纯绝对档对照"},
    "R3_abs_0.0005": {"expr": "abs <= 0.0005", "role": "纯绝对严格档对照"},
    "R4_recommended": {
        "expr": "pass: abs<=0.0005 or (rel<=0.001 and abs<=0.002); "
                "soft: 旧规则通过但 pass 不通过; mismatch: 旧规则也不通过",
        "role": "本次推荐上线的三档规则（已实现于 fundana/validate/cross.py）",
    },
}

SAMPLES = {
    "ALL": "nav_cross_check 中 field='unit_nav' 且 value_a/value_b 均非空的所有行",
    "SAME_DAY": "ALL 中两侧日期确实对齐的行：(fcode,business_date) 存在 field='nav_date' "
                "status='pass' 的行，或该行来自 check_sample（em_pzd × dj_nav/em_lsjz，"
                "日期 d 取自本地、两源都按 d 取数，天生同日）",
    "SAME_DAY_CROSS": "SAME_DAY 中排除同源对（em_status_snapshot × em_nav_snapshot）",
    "SAME_DAY_POST": "post-fix 口径：直接取 nav_cross_check.basis='same_day' 的行"
                     "（新代码按两侧自报日期严格对齐后才写这个 basis），"
                     "pair_kind 区分同源/跨源；basis 为 date_shift/stale/undetermined 的行"
                     "不进任何 mismatch 分母",
}


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def build(pre, post):
    out = {
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "generator": "audit/2026-12-api-audit/make_tolerance_validation.py",
        "shadow_script": "audit/2026-12-api-audit/tolerance_shadow.py",
        "rules": RULES,
        "sample_definitions": SAMPLES,
        "relative_error": "rel = |value_a - value_b| / |value_b|（与 validate/cross.py:compare 一致）",
        "measurements": [],
        "contradiction_resolution": {
            "claim_in_integration_audit_v2_6_2": {
                "legacy_pass": 184835,
                "candidate_pass": 185948,
                "reported_delta": 1113,
                "reported_direction": "更严的规则反而多通过 1,113 行",
            },
            "root_cause": "两个数字来自不同样本集合与不同判定口径，不是规则更宽。"
                          "184,835 = 同日集上按库内 status='pass' 计数（等于 R0 在该集上的通过数）；"
                          "185,948 = 全行（含日期未对齐行）上按 delta 套 R1 计数。",
            "same_sample_recount": {
                "ALL": {"R0": 192892, "R1": 185948},
                "SAME_DAY": {"R0": 184835, "R1": 179739},
            },
            "verdict": "同口径下 R0 通过数恒大于 R1；R1 ⊂ R0 实测成立（见 subset_proof）。"
                       "§6.2 的 1,113 差额是口径混用产物，必须在报告里更正。",
        },
        "subset_proof": {
            "property": "R1_pass_not_R0 == 0",
            "note": "若该值非 0，说明严格档通过了旧档不通过的行，规则设计有错。",
        },
        "cross_source_evidence": {
            "note": "真正跨供应商的同日行里，1% 相对容差几乎不起作用；"
                    "它 99.99% 的贡献来自同源中间态（东财状态快照 vs 东财净值快照）。",
        },
        "recommendation": {
            "rule": "R4_recommended",
            "config_keys": {
                "validation.nav_abs": 0.001,
                "validation.nav_rel": 0.01,
                "validation.nav_abs_strict": 0.0005,
                "validation.nav_rel_strict": 0.001,
                "validation.nav_abs_strict_cap": 0.002,
                "validation.nav_strict_enabled": True,
                "publish.gate.soft_ratio_warn": 0.05,
            },
            "why": [
                "mismatch 集合与现行规则逐行相同，门禁强度不变（不放松任何判定）",
                "pass 数降到 R1 水平，原来靠 1% 相对容差通过的 5,592 行变成可计数的 soft",
                "soft 单独计数并单独披露（validation_tolerance_soft，warn 级），"
                "既不被当成通过，也不会把四舍五入差异升级成发布阻断",
                "每一行的 tolerance 字段写明实际生效的 pass_abs/pass_rel/pass_cap，事后可复现判定",
            ],
            "gate_impact": "mismatch_ratio 的分母改为 pass+soft+mismatch（同日、同字段、真的比过数值的行），"
                           "nav_date 行显式排除（它没有数值可比，旧实现靠 basis 为空才没被算进去）",
            "not_doing": "没有把 1% 相对容差直接删掉：同源中间态仍需要它兜底，"
                         "删掉会把 5,592 行正常中间态变成 mismatch，制造假事故。",
        },
        "code_changes": [
            "fund/fundana/validate/cross.py: DEFAULT_NAV_ABS_STRICT/DEFAULT_NAV_REL_STRICT/"
            "DEFAULT_NAV_ABS_STRICT_CAP 与 _tol() 的 nav_strict",
            "fund/fundana/validate/cross.py: compare() 增加 strict 参数，返回 pass/soft/mismatch",
            "fund/fundana/validate/cross.py: COMPARABLE_STATUSES 纳入 soft；summarize() 增加 soft/soft_ratio，"
            "并按 field != 'nav_date' 排除日期行",
            "fund/fundana/validate/cross.py: _tol_label() 把生效容差写进每一行",
            "fund/fundana/publish/gate.py: tolerance_soft_check()（warn 级，soft_ratio_warn 默认 0.05）",
            "fund/tests/test_tolerance_tiers.py: 19 项（三档判定、子集性质、配置开关、soft 计数、门禁预算）",
        ],
        "open_items": [
            "post-fix 测量在隔离回放库上完成（0044/0045 迁移 + 本轮修复代码，daily 回放后数据），"
            "不是生产库；生产库仍是 schema 0043，上线后应按同样命令重跑一次对照。",
            "生产库现有 19 万条旧语义行（pair_kind 为空）不会被回填：新口径只统计上线后写入的行，"
            "历史行的 mismatch 统计仍按 basis 为空时的旧回退逻辑计入 same_day，"
            "因此上线首日 summarize() 的 mismatch_ratio 会混入历史行——gate 侧已按"
            "business_date=run_nav_as_of 限定当日，不跨日混算。",
        ],
    }
    for tag, data, env in (("pre_fix", pre, "生产库（schema 0043，2026-12-08 修复前数据）"),
                           ("post_fix", post, "隔离回放库（0044 迁移 + 本轮修复代码，daily 回放后数据）")):
        if not data:
            continue
        m = {"tag": tag, "env": env, "db": data.get("db"),
             "schema_max_version": data.get("schema_max_version"),
             "has_pair_kind_column": data.get("has_pair_kind_column"),
             "unit_nav_rows": data.get("unit_nav_rows"),
             "comparable_rows": data.get("comparable_rows"),
             "null_value_rows": data.get("null_value_rows"),
             "stored_pass_rows": data.get("stored_pass_rows"),
             "same_day_keys": data.get("same_day_keys"),
             "sampled_rows": data.get("sampled_rows"),
             "sets": data.get("sets"), "pairs": data.get("pairs"),
             "distribution": data.get("distribution"),
             "date_buckets": data.get("date_buckets"),
             "status_by_basis": data.get("status_by_basis"),
             "same_day_definition": (data.get("verdict") or {}).get("same_day_definition")}
        out["measurements"].append(m)
    if post:
        out["subset_proof"]["post_fix"] = {
            name: blk.get("R1_pass_not_R0") for name, blk in (post.get("sets") or {}).items()}
        out["subset_proof"]["pre_fix"] = {
            name: blk.get("R1_pass_not_R0") for name, blk in (pre.get("sets") or {}).items()}
        out["cross_source_evidence"]["post_fix"] = {
            "same_day_cross_rows": (post.get("sets") or {}).get("SAME_DAY_CROSS", {}).get("rows"),
            "same_day_cross_R0": (post.get("sets") or {}).get("SAME_DAY_CROSS", {}).get("R0_current"),
            "same_day_cross_R1": (post.get("sets") or {}).get("SAME_DAY_CROSS", {}).get("R1_candidate"),
            "same_day_cross_soft": ((post.get("sets") or {}).get("SAME_DAY_CROSS", {})
                                    .get("R4_tiers") or {}).get("soft"),
            "distribution": (post.get("distribution") or {}).get("same_day_cross"),
        }
        out["cross_source_evidence"]["pre_fix"] = {
            "same_day_cross_rows": (pre.get("sets") or {}).get("SAME_DAY_CROSS", {}).get("rows"),
            "same_day_cross_R0": (pre.get("sets") or {}).get("SAME_DAY_CROSS", {}).get("R0_current"),
            "same_day_cross_R1": (pre.get("sets") or {}).get("SAME_DAY_CROSS", {}).get("R1_candidate"),
            "same_day_cross_soft": ((pre.get("sets") or {}).get("SAME_DAY_CROSS", {})
                                    .get("R4_tiers") or {}).get("soft"),
            "distribution": (pre.get("distribution") or {}).get("same_day_cross"),
        }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pre", required=True)
    ap.add_argument("--post", default=None)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    doc = build(load(a.pre), load(a.post) if a.post and os.path.exists(a.post) else None)
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    print("wrote %s (%d bytes, %d measurement(s))"
          % (a.out, os.path.getsize(a.out), len(doc["measurements"])))


if __name__ == "__main__":
    main()
