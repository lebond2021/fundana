
import json, sys, pathlib, datetime
sys.stdout.reconfigure(encoding='utf-8')
root = pathlib.Path('.')
rep = root/'audit/reports/current/source_test_results.json'
d = json.load(open(rep, encoding='utf-8'))
S = root/'audit/2026-12-api-audit/stage69'
def L(n):
    return json.load(open(S/n, encoding='utf-8'))

cov = L('coverage_recompute.json')
cap = L('cap_study.json')
core10 = L('core10_study.json')
boards = L('boards_study.json')
long5 = L('long5y_study.json')
cohort = L('cohort_study.json')
shares = L('shares_study.json')
share_gate = L('share_gate.json')
classify = L('classify_raw.json')
basisv = L('basis_verify.json')
dry_tx = L('dryrun_tx.json')
dry_dj = L('dryrun_dj.json')
dj_gap = L('dj_gap.json')
attr = L('attr_summary.json')

stage69 = {
  "metadata": {
    "stage": "6.9",
    "window": "2026-12-10T17:55+08:00 .. 2026-12-10T19:40+08:00",
    "instruction_ref": "m15789 (19 sections)",
    "repo": "C:/Users/nick/Documents/fund/fund",
    "git": {
      "head": "438839a",
      "code_commits": ["c81be58", "304f122", "8fc5832", "438839a"],
      "pushed": True,
      "remote": "https://github.com/lebond2021/fundana.git",
      "actions_used": False
    },
    "production": {
      "image": "fundana:1.0.10",
      "image_id": "sha256:fade92004c2eaf08637650fe63152a772d555d5945bb7bca72336957681cdc6b",
      "image_alias": "fundana:1.0.10-rc1",
      "git_sha_build_arg": "8fc5832",
      "schema": "0058",
      "generation": 97,
      "publication_id": "908d533c7a444b9ca30bdd2b9fec6890",
      "nav_as_of": "2026-12-09",
      "metric_as_of": "2026-12-09",
      "containers": ["fundana-api", "fundana-scheduler"],
      "health": "healthy",
      "previous": ["fundana:1.0.9 (sha256:169537687ff4...)", "fundana:1.0.7 (sha256:7a72ea02...)"]
    }
  },
  "regression": {
    "host": {"tests": 1451, "skipped": 12, "passed": 1439, "seconds": 139.7,
             "note": "1451 collected incl. 12 skipped; non-skipped 1439"},
    "image": {"tests": 1451, "skipped": 12, "seconds": 144.6},
    "delivered_py_files": 138,
    "sha_mismatch": 0,
    "new_suites": ["tests/test_stage69.py (11 + 9 = 20)", "tests/test_stage69_gate_matrix.py (8)"],
    "fixed_after_first_run": [
      "tests/test_schema_boot.py::test_serve_calls_ensure_schema_before_serving -> renamed test_serve_prepares_schema_before_serving",
      "tests/test_coverage_policy.py: MONDAYS += 2026-12-07; weekly fixture semantics documented"
    ]
  },
  "code_changes": [
    {"id": "F-60", "module": "fundana/coverage_policy.py",
     "detail": "due_basis six values (calendar/carryover_missed/weekly_no_cadence/conservative_class/lifecycle_pending/not_due_calendar); _is_due by basis; build_row emits due_basis/missed_expected/latest_expected/weekly_stale; summarize emits due_basis_mix/weekly_stale_over_30td + by_class due_calendar/due_carryover/due_no_cadence/weekly_stale",
     "constants": {"WEEKLY_STALE_TD": 30}},
    {"id": "F-58", "module": "fundana/backup.py::_db_facts",
     "detail": "adds published_nav_as_of, published_metric_as_of, db_latest_nav_date, db_latest_metric_date, backup_created_at, nav_as_of_source; nav_as_of kept for compatibility"},
    {"id": "F-59", "module": "fundana/freshness.py::publication_view + fundana/api/server.py",
     "detail": "returns {at_publication, current, published_nav_as_of, published_metric_as_of, derived, note}; /rankings meta gains freshness_scope=at_publication, freshness_current, freshness_derived"},
    {"id": "F-61", "module": "fundana/strategy_evidence.py",
     "detail": "research.provenance=asserted vs computed.provenance=recomputed_from_pit_snapshots; computed rank_ic_fwd180_mean=-0.019, ci95 [-0.0983,0.0566], cohorts_with_fwd180=10"},
    {"id": "S14", "module": "fundana/api/server.py::prepare_schema + fundana/db.py::pending_migrations",
     "detail": "serve refuses implicit migration (SystemExit(3)) unless FUNDANA_AUTO_MIGRATE in (1,true,yes,on); pending_migrations reads mode=ro"},
    {"id": "S5.2", "module": "tests/test_metric_reference.py",
     "detail": "dividend docstring fixed: D = dAcc - dNav = 0.050 -> +3%; new D=0.030 -> +1%; new multi-dividend compounding 4.051% (reinvested) vs 4.000% (cash)"},
    {"id": "S5.3", "module": "fundana/metrics/window.py + engine.py",
     "detail": "split_kind(clean|unproven), CLEAN_SPLIT_FACTORS, split_events/split_unproven counted into undefined_reasons_json"},
    {"id": "S13", "module": "fundana/multisource.py (new) + fundana/daily.py + server.py",
     "detail": "DEFAULTS tx_nav limit 40 / dj_nav limit 10, enabled=False, dry_run=True, budgets clamp-only; per-source try/except; hooked between gap_queue and runcontext.build; /api/v1/meta/multisource"}
  ],
  "return_reconstruction": {
    "basis_distribution_365d": basisv.get("by_basis"),
    "verdict_counts": basisv.get("verdicts"),
    "verdict_funds_sample": (basisv.get("funds") or [])[:15],
    "verdict_funds_note": "full per-fund verdicts in audit/2026-12-api-audit/stage69/basis_verify.json",
    "gaps": basisv.get("gaps"),
    "zero_drawdown_summary": {"count": len(basisv.get("zero_drawdown") or []),
                               "note": "full list in basis_verify.json; 116 mostly_flat_quotes + 56 near_zero_vol + 0 genuine"},
    "accum_proxy_47": {
      "all_annual_null": True,
      "first_nav_range": "2026-10-23 .. 2026-11-20",
      "span_days_range": [18, 106],
      "sources": ["em_b1", "em_pzd"],
      "note": "new funds only; excluded from percentile and scoring today"
    },
    "price_return_proxy_213907": {
      "flags": ["return_proxy"],
      "is_comparable": 0,
      "screen_decision": {"layer_reached": "L1", "passed": 0, "reasons": ["metric_return_proxy"]},
      "metrics": {"annual_pct": 1.46, "vol_pct": 3.76, "mdd_pct": 4.71, "sharpe": -0.047, "sortino": 0.578, "calmar": 0.310},
      "blocked": True
    },
    "dividend_semantics": {
      "identity": "D = dAcc - dNav",
      "case_3pct": {"nav": [1.000, 0.980], "acc": [1.000, 1.030], "D": 0.050, "total_return_pct": 3.0},
      "case_1pct": {"nav": [1.000, 0.980], "acc": [1.000, 1.010], "D": 0.030, "total_return_pct": 1.0},
      "multi_dividend": {"path": [[1.000,1.000],[0.980,1.030],[0.970,1.040]],
                          "chained_pct": 4.051, "cash_basis_pct": 4.000,
                          "note": "chained = reinvest at ex-div NAV; cash = dAcc/acc0; both legitimate, code uses chained"},
      "test_file": "tests/test_metric_reference.py"
    },
    "gap_stats": {"dropped_obs_gt0": 883, "return_span_lt_360": 1007,
                  "old_report_values": {"dropped_obs_gt0": 874, "return_span_lt_360": 942},
                  "sample_30_median_gap_days": 1, "sample_30_max_gap_days": [8, 11]},
    "open": "F-66: mdd of gap funds is observed-only, not labeled"
  },
  "risk_metrics": {
    "sortino_contract": {"mar_default": 0.0, "mar_per": "(1+MAR)^(1/freq)-1",
                          "numerator": "annual_dec - MAR", "denominator": "downside deviation over all obs below mar_per"},
    "cap_study": cap,
    "zero_drawdown_172": {"mostly_flat_quotes": 116, "near_zero_vol": 56, "genuine_low_drawdown": 0,
                           "annual_vol_range_pct": [0.11, 1.38], "flat_share_range": [0.487, 0.789],
                           "verdict": "quote-precision artifact, not a quality signal"},
    "weights_derived": {"w_sortino": 0.087, "w_sharpe": 0.107, "w_calmar": 0.044,
                         "formula": "formal = 0.45*SHORT_FORMAL + 0.55*LONG_FORMAL"},
    "open": ["bond_short sortino constant for 63.3% of members (D-64)"]
  },
  "coverage": {"recompute": cov, "source_file": "audit/2026-12-api-audit/stage69/coverage_recompute.json"},
  "classification": {
    "style_counts": classify.get("style_dist"),
    "type_text_counts": classify.get("type_dist"),
    "metrics_by_style": classify.get("metric_by_style"),
    "coverage": classify.get("coverage"),
    "note": "type_text says 1 convertible but style classifier says 601 -> name is not a classification basis"
  },
  "shares": {"study": shares, "gate": share_gate,
              "open": ["F-62 fund_family corrupted", "F-63 rookie family rep by score (max 0.24pp cost gap)"]},
  "boards": {"study": boards, "long5y": long5, "core10_ab": core10},
  "attribution": {"summary_file": "audit/2026-12-api-audit/stage69/attr_summary.json",
                   "gen96": {"run_id": "20261209T073753-screen-a6bbca", "publication_id": "25b882d696c04f74851e5d525a0e75fa", "nav_as_of": "2026-12-08"},
                   "gen97": {"run_id": "20261210T171730-screen-b1afd9", "publication_id": "908d533c7a444b9ca30bdd2b9fec6890", "nav_as_of": "2026-12-09"},
                   "board_counts": {"stable": [56, 33], "enhanced": [0, 11], "core": [38, 42], "core10": [10, 10],
                                     "long": [0, 20], "watch": [63, 107], "locked": [7, 13], "rookie": [30, 30]},
                   "causes": {
                     "stable": "_formal_board_counts quota coupling: enhanced=0 -> no ratio (56); enhanced=11 -> cap=int(min(33,11)/0.25)=44 -> stable 33 + enhanced 11",
                     "enhanced": "positive_ratio_pct newly available (gen96 reason positive:missing at L6E)",
                     "long": "5y coverage: coverage_ratio_5y 0.0 -> 1.0, effective_years_5y 4.997, has_5y_annual true",
                     "watch": "buyable_confirmed_no for all 107"
                   },
                   "not_a_quality_improvement": True},
  "strategy": {"cohort_study": {k: cohort[k] for k in cohort if k in
                 ("cohorts", "summary", "rule_summary", "notes")},
                "ic_fwd180_mean": -0.0190, "ic_fwd180_ci95": [-0.0983, 0.0566],
                "ic_fwd90_mean": -0.0189,
                "mature_forward_cohorts": 0,
                "forward_observation_rows": 175932,
                "forward_observation_all_not_ready": True,
                "dsr": None,
                "n_trials": 14,
                "asserted_rank_ic": 0.3722,
                "asserted_vs_computed": "contradict in sign; computed is the evidence"},
  "pit": {"fund_metric_invalid_rows": 296100, "retained": True,
           "snapshots": {"table": "fund_metric_snapshot", "periods": 12,
                          "range": ["2023-12-31", "2026-09-30"], "rows_per_period": [16761, 24054]},
           "historical_recompute_2026_12_04": 25179,
           "rule": "displayable, not admissible for strict OOS or predictive claims"},
  "multisource": {"config_defaults": {"tx_nav": {"enabled": False, "dry_run": True, "limit": 40},
                                       "dj_nav": {"enabled": False, "dry_run": True, "limit": 10},
                                       "eid": {"enabled": False, "role": "arbiter_only"}},
                   "dry_run_tx": dry_tx, "dry_run_dj": dry_dj, "dj_gap": dj_gap,
                   "verdict": "value is historical holes and dispute arbitration, not same-day gaps"},
  "deployment": {"window_start": "2026-12-10T18:29+08:00",
                  "backup": {"path": "backups/20261210T182952-pre-1.0.8", "bytes": 8292167680,
                              "valid": True, "quick_check": "ok", "schema": "0058", "generation": 97,
                              "published_nav_as_of": "2026-12-09", "db_latest_nav_date": "2026-12-09",
                              "nav_as_of_source": "published", "includes_raw": False},
                  "deploy_1_0_9": {"at": "2026-12-10T19:05+08:00", "image_id": "sha256:169537687ff4..."},
                  "deploy_1_0_10": {"at": "2026-12-10T19:24+08:00", "image_id": "sha256:fade9200..."},
                  "schema_migrations_applied": [],
                  "prepare_schema_guard": "pending_migrations empty -> allowed, no SystemExit(3)"},
  "natural_windows": {
    "2026-12-10T21:30": "PENDING (report cutoff 19:40)",
    "1.0.7_consecutive_qualified_days": "0/3",
    "1.0.10_consecutive_qualified_days": "0/3 (from 19:24)",
    "2026-12-12": "Saturday, not a trading day"
  },
  "verdicts": {
    "return_reconstruction": "PARTIAL",
    "risk_metric_accuracy": "PASS (boundary: bond_short sortino constant for 63.3%)",
    "fund_classification": "PARTIAL",
    "screening_scientific_validity": "RESEARCH_ONLY",
    "strategy_predictive_evidence": "INSUFFICIENT",
    "coverage_policy": "ACTIVE_PILOT",
    "pit_integrity": "PARTIAL",
    "source_automation": {"tx_nav": "DISABLED_AVAILABLE", "dj_nav": "DISABLED_AVAILABLE", "eid": "ARBITER_ONLY"},
    "production_safety": "PASS (conditional: no new schema this round)",
    "natural_acceptance": "0/3",
    "production": "1.0.10 RUNNING",
    "git": "COMMITTED_PUSHED",
    "resource_governance": "PASS"
  }
}

d['stage69'] = stage69
d['stage'] = '6.9'
d['generated_at'] = '2026-12-10T19:40:00+08:00'
json.dump(d, open(rep, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
print('written', rep.stat().st_size)
print('basis_distribution' in str(basisv.keys()), list(basisv.keys())[:12])
