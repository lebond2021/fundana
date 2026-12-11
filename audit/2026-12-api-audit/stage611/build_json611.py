
import json, pathlib, datetime
p = pathlib.Path('audit/reports/current/source_test_results.json')
d = json.loads(p.read_text(encoding='utf-8'))
now = '2026-12-11T11:05:00+08:00'

stage = {
  "metadata": {
    "task": "Stage 6.11 (m18076)", "window": "2026-12-11T08:11+08:00 -> 2026-12-11T11:05+08:00",
    "scope": "总收益与公司行为证据 / 持仓准确性 / L8R / 生命周期 / 已成熟前瞻 / 赎回费 / 同日幂等 / 生产",
    "baseline": {"image": "fundana:1.0.15", "image_id": "sha256:b2ccb91a2f20ef1d44abb187b322832bcf81ed69d0f9cab999db1caf46e2e40c",
                 "schema": "0059", "generation": 99, "publication": "e270edc3de454a448891ddcc634055a1", "nav_as_of": "2026-12-10"},
    "production_after": {"image": "fundana:1.0.18", "image_id": "sha256:de1da6d1f3d91cfb8f44f8da761ba0b32fb88fa1314527606095f769cd851a41",
                 "schema": "0063", "migrations": 63, "tables": 82, "generation": 100, "publication": "19d13f5a71a5469fa7a93078370b418a", "nav_as_of": "2026-12-10"},
    "evidence_dir": "audit/2026-12-api-audit/stage611/"
  },
  "holdings_repair": {
    "root_cause": "parsers._zqcc_rows 按 td 序号取列，披露表夹带价格列时整行右移：cells[3] 读进价格当 pct_nav",
    "case_003155_2026Q3": {"row": "019792 25国债19", "pct_nav": 99.57, "market_value_wan": 445.88,
      "implied_nav_wan": 447.81, "peer_implied_nav_wan_range": [149379, 149839], "ratio": 334,
      "conclusion": "列错位而非市值单位错误；真实净资产约 149.5 亿，该券实际占比约 0.30%"},
    "batches": [
      {"run_id": "20261211T093245-holdings-repair-577319", "funds": 1207, "ok": 1207, "fail": 0, "rows": 47248, "periods": 3615},
      {"run_id": "20261211T094708-holdings-repair-0ff40e", "funds": 1220, "ok": 1220, "fail": 0, "rows": 70304, "periods": 3623}
    ],
    "before_after_2026Q3": {
      "rows": [147513, 108225],
      "implied_nav_ratio_gt2": [1793, 111], "implied_nav_ratio_gt5": [446, 0], "implied_nav_ratio_gt50": [61, 0],
      "implied_nav_ratio_max": [6238, 2.9],
      "weight_sum_gt100": [1654, 489], "weight_sum_gt120": [1094, 72], "weight_sum_gt200": [145, 0],
      "weight_sum_max_pct": [312.2, 183.75], "single_bond_pct_nav_gt100": [7, 5],
      "bond_class_rows": {"convertible": [111926, 58071], "other": [405123, 22453], "rate": [329113, 22704], "credit": [54378, 7262]}
    },
    "caveat": "权重合计 >100% 不自动等于错误（杠杆/净值分母/正回购）；可判定错误的是同基金同期反推净资产不一致"
  },
  "l8r": {
    "prototype_fact": "risk_gate.py 只读 pct_nav（top10=sum 前10、top1、credit_issuer 聚合），不使用 market_value_wan",
    "gen100_run": "20261211T073802-screen-2e8975", "nav_as_of": "2026-12-10",
    "layers": {"L5": 1986, "L6C": 1976, "L1": 1804, "L2": 1359, "L6E": 850, "L3": 442, "L9": 153, "L5.5": 54, "L8": 51, "L8R": 11, "L7": 34},
    "reach_L8_plus": 215,
    "reported_30_explained": "30 = 含 risk:* 原因的全部失败基金，不等于 L8R 层人数",
    "after_repair": {"unblocked": ["003039","003040","006934","008761","016662","016663","017509","018665","660016"],
      "still_blocked": {"002807": "top10+top1", "006896": "top10"},
      "newly_blocked": {"006932": "bond_credit top1", "006933": "bond_credit top1", "012356": "bond_short top1",
        "012357": "bond_short top1", "018478": "bond_short top1", "015489": "bond_short top10", "015490": "bond_short top10"}}
  },
  "corporate_actions": {
    "source_validation": {"em_fhpg": "FundArchivesDatas.aspx?type=fhpg 对 003155/000003/213907 返回 12 字节空；fhpg_000003.html 404 → 不可用",
      "em_pzd": "pingzhongdata Data_netWorthTrend[].unitMoney 文本存在但金额为空（'分红：每10份派现金元'），只作除息日证据"},
    "acc_nav_semantics": {"verified_sample": 14, "gap_minus_cash_zero": True,
      "examples": {"008721": [0.1198, 0.1198], "006896": [0.0565, 0.0565], "050027": [0.4517, 0.4517]},
      "conflict": {"290009": {"gap": 0.0298, "conflict_events": 1, "events": 13}},
      "conclusion": "acc_nav = 单位净值 + 累计现金分红（不复利），不是分红再投资总收益"},
    "schema": {"migration": "0061_corporate_action.sql", "tables": ["fund_corporate_action", "fund_corporate_action_state"]},
    "backfill_runs": [{"run_id": "20261211T100229-corporate-actions-9e6009", "funds": 149, "events": 519, "inserted": 519, "no_event": 81, "conflict": 2},
                       {"run_id": "20261211T101710-corporate-actions-e4b0d7", "funds": 149, "events": 701, "inserted": 182, "updated": 5, "no_event": 75, "conflict": 2}],
    "db_state": {"dividend_VENDOR_CONSISTENT": 506, "dividend_CONFLICT": 2, "split_DERIVED_SERIES": 10, "VENDOR_DECLARED": 1},
    "split_factor_fix": {"migration": "0062_split_factor_shares.sql", "semantics": "份额倍数（1 份 -> factor 份）",
      "bug": "首版存净值倍数（互为倒数），把折算算成 -50%：010983 -5.08%、519161 -6.22%"},
    "known_gap": "金额全部为 Δacc-Δnav 推导值，无管理人公告金额；周更基金曾整体漏采（008012 -3.69pp），已用恒等式分支覆盖"
  },
  "refcalc": {
    "module": "fundana/metrics/refcalc.py", "caps": {"sharpe": 5.0, "sortino": 10.0, "calmar": 20.0},
    "sample": 149, "as_of": "2026-12-10", "rf": 0.0164, "mar": 0.0,
    "sample_mix": {"bond_short": 30, "weekly": 30, "risk_estimable_zero": 30, "low_vol": 30, "board_members": 30, "overlap": "允许重合"},
    "diff": {"total_return_pct": {"n": 110, "max_abs": 5.4802, "median_abs": 0.1323, "n_gt_tol": 4},
             "annual_dec": {"n": 110, "max_abs": 0.0545, "median_abs": 0.0014, "n_gt_tol": 0},
             "vol_dec": {"n": 110, "max_abs": 0.2832, "median_abs": 0.0001, "n_gt_tol": 19},
             "mdd_dec": {"n": 110, "max_abs": 0.7071, "median_abs": 0.0062, "n_gt_tol": 55},
             "sharpe": {"n": 110, "max_abs": 4.2393, "median_abs": 0.5097, "n_gt_tol": 107},
             "sortino": {"n": 103, "max_abs": 7.1028, "median_abs": 0.0165, "n_gt_tol": 49},
             "calmar": {"n": 103, "max_abs": 6.2632, "median_abs": 0.1429, "n_gt_tol": 67}},
    "verdict": "收益/年化口径一致（0/110 超 0.5pp）；比率与回撤差异来自生产用供应商 growth 链 + 周频采样，不是实现差异"
  },
  "fees": {
    "bug": "fees/holding.py h>=365 -> 0.0 无条件免收；model.pick_redemption first-match 命中惩罚档",
    "run": "20261211T100921-fees-recompute-c2b553",
    "recompute": {"funds": 8644, "changed": 1799, "unchanged": 6845, "unknown_365": 1701, "meta_vs_tier_mismatch": [326, 0]},
    "coverage": {"funds_with_meta": 8582, "no_tier_table": 226, "computable_six_horizons_pct": 79.6,
                 "computable_count": 6834, "fee_positive_at_365_tier_based": 580, "meta_pos_at_365_old": 591},
    "unknown_reason": "1,583 只全无天数档位（定期开放/封闭期）+ '---' 占位档"
  },
  "lifecycle": {
    "migration": "0063_fund_lifecycle.sql", "module": "fundana/lifecycle_state.py", "as_of": "2026-12-11", "funds": 9215,
    "dist": {"ACTIVE/NOT_DUE/AVAILABLE": 7972, "TERMINATED": 494, "UNKNOWN/UNKNOWN/AVAILABLE": 372,
             "UNKNOWN/UNKNOWN/NOT_CHECKED": 314, "UNKNOWN/UNKNOWN/NO_VENDOR_NAV_SERIES": 40,
             "ACTIVE/DUE/AVAILABLE": 20, "ACTIVE/UNKNOWN/AVAILABLE": 3},
    "no_nav_funds": 354, "no_nav_from_1208_batch": 221, "names_ending_T": 215,
    "due_yes_scope": {"universe": 8427, "covered_2026_12_10": 7770, "pct_12_10": 92.20, "pct_12_09": 92.81, "pct_12_04": 98.65},
    "rule": "查不到商业渠道净值只能记 availability，不得反推 NOT_DUE，不得据此缩小到期分母（D-70）"
  },
  "forward_research": {
    "observation": {"matured": 22903, "not_ready": 27395, "horizon_not_due_90_180_365": [50298, 50298, 50298], "cohorts": 11, "note": "22903 是观察行，不是 cohort 数；11 个 cohort 窗口重叠，本质一个市场时段"},
    "pool_30d": {"all": {"n": 22903, "mean_pct": -0.0948, "neg_ratio": 0.567},
                 "bond_stable": {"n": 963, "mean_pct": -0.2132, "neg_ratio": 0.715},
                 "bond_core": {"n": 386, "mean_pct": -0.2172, "neg_ratio": 0.707},
                 "bond_core10": {"n": 80, "mean_pct": -0.2544, "neg_ratio": 0.850},
                 "bond_enhanced": {"n": 397, "mean_pct": -0.3121, "neg_ratio": 0.804},
                 "bond_long": {"n": 125, "mean_pct": -0.3891, "neg_ratio": 0.784},
                 "bond_rookie": {"n": 270, "mean_pct": -0.1560, "neg_ratio": 0.544}},
    "controls": {"random_draws": 200,
                 "board_vs_style_excess_pp": {"stable": -0.1523, "core": -0.1559, "core10": -0.1619, "enhanced": 0.05, "long": -0.312, "rookie": -0.1156},
                 "board_vs_random_quantile": {"stable": 0.12, "core": 0.067, "core10": 0.073, "enhanced": 0.024, "long": 0.028, "rookie": 0.124}},
    "verdict": "INSUFFICIENT：除 enhanced 与自身风格持平，各榜落在同数量随机分布下沿；单一重叠窗口不足以断言策略有效或无效"
  },
  "same_day_idempotency": {
    "code": "publish/signature.py 实质业务内容指纹 + 0060 supersedes_publication_id/revision_reason + forward_cohort.is_revision",
    "real_sample": "12-10 gen98/gen99 同 nav 日、成员相同却各占一代（F-69 原始发现）",
    "isolated_tests": 27, "production_natural_trigger": "PENDING"
  },
  "multisource": {"dj": {"mode": "dry_run", "runs": ["20261210T232835-nav-fuse-172067", "20261210T232847-nav-fuse-8a589e"], "codes": 10, "inserted": 40, "skipped_existing": 8921, "conflicts": 0},
                  "tx": {"enabled": False, "requests": 0}, "eid": {"rounds": 0, "note": "HTTPS 握手问题未解决"}},
  "migration_guard": {"new_migrations": ["0060_publish_revision.sql", "0061_corporate_action.sql", "0062_split_factor_shares.sql", "0063_fund_lifecycle.sql"],
                      "applied_via": "bootstrap --migrate", "reverse_test": "NOT_RUN（待迁移时 serve 拒启反例未做）"},
  "regression": {"host": {"tests": 1541, "skipped": 12, "status": "OK", "seconds": 156.9},
                 "image": {"tag": "fundana:1.0.18", "tests": 1541, "skipped": 12, "status": "OK", "seconds": 172.5},
                 "new_test_files": {"tests/test_stage611_fees.py": 6, "tests/test_stage611_corporate.py": 8,
                                    "tests/test_refcalc.py": 8, "tests/test_stage611.py": 6, "tests/test_publish_signature.py": 21}},
  "deployment": {"protection_point": {"path": "backups/pre1016-holdings/20261211T085850-pre-1.0.16-holdings-repair",
                                     "at": "2026-12-11T08:58+08:00", "valid": True, "quick_check": "ok",
                                     "nav_rows": 10460360, "includes": ["reports", "raw"], "label": "PROTECTED"},
                 "steps": [{"at": "09:0x", "image": "1.0.17", "image_id": "sha256:245c9a0cedc7c973411cf926d1563d5fe5f24727d8fe4d1716b6ed99ff6895c5", "migrations": ["0060", "0061"], "tables": [77, 79]},
                           {"at": "10:20", "migrations": ["0062"]}, {"at": "10:26", "migrations": ["0063"], "tables": 82},
                           {"at": "10:45", "image": "1.0.18", "image_id": "sha256:de1da6d1f3d91cfb8f44f8da761ba0b32fb88fa1314527606095f769cd851a41", "git_sha": "6155e5d", "containers": "api+scheduler healthy"}],
                 "deviation": "0062/0063 与三次数据修复在 08:58 保护点之后执行，未新建保护点（F-80）"},
  "natural_windows": {"2026-12-10T213001-daily-d4c52e": {"status": "skipped", "reason": "coverage_below_publish_threshold",
                        "candidate_pct": 88.64, "eligible_pct": 92.38, "blocked_by": ["due_coverage_below_97"], "image": "1.0.15"},
                      "2026-12-11T073000-daily-62d1fd": {"status": "success", "trigger": "auto", "image": "1.0.15",
                        "publication": "19d13f5a71a5469fa7a93078370b418a", "generation": 100, "nav_as_of": "2026-12-10",
                        "effective_date": "2026-12-04", "effective_coverage_pct": 95.09, "max_coverage_pct": 88.88},
                      "manual_runs_same_day": ["20261210T230800-daily-0464e5", "20261210T232038-daily-de29ef"],
                      "acceptance": {"image": "1.0.18", "from": "2026-12-11T10:45+08:00", "count": "0/3"}},
  "verdicts24": {
    "Return Reconstruction": "PARTIAL", "Risk Metric Accuracy": "PARTIAL", "Risk Score Scientific Validity": "RESEARCH_ONLY",
    "Fundamental Risk Coverage": "PARTIAL", "Fund Classification": "INSUFFICIENT", "Share-class Integrity": "PARTIAL",
    "Holding Cost Accuracy": "PARTIAL", "Board Scientific Validity": "RESEARCH_ONLY", "Decision-chain Reproducibility": "PARTIAL",
    "Strategy Predictive Evidence": "INSUFFICIENT", "Forward Observation Integrity": "PASS", "Coverage Policy": "ACTIVE_PILOT",
    "PIT Integrity": "PARTIAL", "Source Automation": "PARTIAL", "Production Safety": "PARTIAL",
    "Natural Acceptance": "PENDING 0/3", "Production Deployment": "DEPLOYED", "Git": "COMMITTED-PUSHED",
    "Resource Governance": "PASS", "Corporate Action Evidence": "PARTIAL", "Holdings Data Integrity": "PARTIAL",
    "L8R Risk Gate Validity": "PARTIAL", "Actual Forward Research Results": "INSUFFICIENT",
    "Same-day Publication Idempotency": "CODE+ISOLATED"
  },
  "new_defects": {
    "F-72": "持仓 pct_nav 列错位（FIXED，残留 111 个 fund-period 比值 >2）",
    "F-73": "赎回费满一年默认免费（FIXED，20% 无天数档位仍 unknown）",
    "F-74": "split_factor 存成净值倍数（FIXED + 0062）",
    "F-75": "周更基金 unitMoney 为空导致漏分红（FIXED，恒等式分支）",
    "F-76": "生命周期/披露义务/可用性三态混用（FIXED 结构，判定仍 UNKNOWN）",
    "F-78": "到期覆盖率与 nav_as_of 不同源，双门禁真实日期仅 92.20%/92.81%（OPEN）",
    "F-79": "报告把 30 只含 risk 码失败基金写成 L8R 拦截（BY-DESIGN 文档修正）",
    "F-80": "数据修复与 0062/0063 在保护点之后执行（OPEN 流程）"
  },
  "defect_totals": {"total": 80, "FIXED": 66, "PARTIAL": 4, "OPEN": 5, "BY-DESIGN": 2, "DEFERRED": 1, "FIXED_pending_production": 1},
  "evidence_files": [
    "audit/2026-12-api-audit/stage611/holdings_after_repair.json",
    "audit/2026-12-api-audit/stage611/probe_holdings_out.json",
    "audit/2026-12-api-audit/stage611/risk_gate611.json",
    "audit/2026-12-api-audit/stage611/risk_gate611b.json",
    "audit/2026-12-api-audit/stage611/fee_coverage611.json",
    "audit/2026-12-api-audit/stage611/forward611.json",
    "audit/2026-12-api-audit/stage611/forward611_result.json",
    "audit/2026-12-api-audit/stage611/forward_control611.json",
    "audit/2026-12-api-audit/stage611/f72_targets.json",
    "audit/2026-12-api-audit/stage611/probe_ca_evidence.py",
    "audit/2026-12-api-audit/stage611/probe_refcalc611.py"
  ]
}
d['stage'] = 'stage611'
d['generated_at'] = now
d['current'] = {
  "stage": "stage611",
  "updated_at": now,
  "production": {"image": "fundana:1.0.18", "image_id": "sha256:de1da6d1f3d91cfb8f44f8da761ba0b32fb88fa1314527606095f769cd851a41",
                 "git_sha": "6155e5d", "schema": "0063", "migrations": 63, "tables": 82,
                 "generation": 100, "publication": "19d13f5a71a5469fa7a93078370b418a", "nav_as_of": "2026-12-10",
                 "metric_as_of": "2026-12-10", "deployed_at": "2026-12-11T10:45+08:00", "containers": "api+scheduler healthy"},
  "git": {"head": "6155e5d", "pushed": True, "remote": "https://github.com/lebond2021/fundana.git", "branch": "main", "actions": "NOT_USED"},
  "verdicts": stage["verdicts24"]
}
d['stage611'] = stage
p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding='utf-8')
print('json bytes', p.stat().st_size)
