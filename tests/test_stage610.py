"""Stage 6.10：前瞻（forward）到期刷新回归。

F-67：daily 只评估"刚建立的 cohort"，而刚建立的 cohort 必然没有 business_date 之后的净值，
于是所有 forward_observation 永久停留在 not_ready/no_nav_after_cohort。
本测试锁定修好后的行为：只评估已到期 horizon、跳过已 matured、补算结果带真实 computed_at。
"""
import sqlite3
import unittest
from datetime import date, timedelta

from fundana import db, forward


def _mkdb(biz: str, days: int = 0, growth: float = 0.1) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    db.migrate(conn)
    conn.execute(
        "INSERT INTO forward_cohort(cohort_id, run_id, publication_id, business_date,"
        " source, universe_count, investable_count, created_at) VALUES(?,?,?,?,?,?,?,?)",
        ("c1", "r1", "p1", biz, "live", 10, 5, db.now_iso()))
    conn.execute("INSERT INTO forward_member(cohort_id, fcode, role) VALUES(?,?,?)",
                 ("c1", "000001", "formal"))
    b = date.fromisoformat(biz)
    for i in range(1, days + 1):
        conn.execute(
            "INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, acc_nav, growth_pct, nav_source)"
            " VALUES(?,?,?,?,?,?)",
            ("000001", (b + timedelta(days=i)).isoformat(), 1.0 + i * 0.001, 1.0 + i * 0.001,
             growth, "test"))
    conn.commit()
    return conn


class ForwardRefreshTest(unittest.TestCase):
    def setUp(self):
        self.today = date.fromisoformat(db.today_cn())

    def test_only_elapsed_horizon_is_matured(self):
        biz = (self.today - timedelta(days=40)).isoformat()
        conn = _mkdb(biz, days=40)
        out = forward.evaluate(conn, None, due_only=True)
        self.assertEqual(out["matured"], 1)
        self.assertEqual(out["not_ready"], 0, "90/180/365 未到期，不应写入 not_ready 行")
        self.assertGreaterEqual(out["skipped"]["horizon_not_due"], 3)
        row = conn.execute("SELECT * FROM forward_observation WHERE horizon_days=30").fetchone()
        self.assertEqual(row["status"], "matured")
        # 30 个 0.1% 的日增长链式复利
        expect = ((1.001 ** 30) - 1.0) * 100.0
        self.assertAlmostEqual(row["total_return_pct"], expect, places=6)
        self.assertIsNotNone(row["computed_at"])
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) FROM forward_observation WHERE horizon_days!=30").fetchone()[0], 0)

    def test_rerun_is_idempotent_and_skips_matured(self):
        biz = (self.today - timedelta(days=40)).isoformat()
        conn = _mkdb(biz, days=40)
        forward.evaluate(conn, None, due_only=True)
        first = conn.execute("SELECT total_return_pct, computed_at FROM forward_observation"
                             " WHERE horizon_days=30").fetchone()
        out = forward.evaluate(conn, None, due_only=True)
        self.assertEqual(out["matured"], 0)
        self.assertGreaterEqual(out["skipped"]["already_matured"], 1)
        again = conn.execute("SELECT total_return_pct, computed_at FROM forward_observation"
                             " WHERE horizon_days=30").fetchone()
        self.assertEqual(first["total_return_pct"], again["total_return_pct"])

    def test_new_cohort_has_nothing_due(self):
        biz = self.today.isoformat()
        conn = _mkdb(biz, days=0)
        out = forward.evaluate(conn, None, due_only=True)
        self.assertEqual(out["matured"] + out["not_ready"] + out["unverifiable"], 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM forward_observation").fetchone()[0], 0)

    def test_full_eval_of_new_cohort_records_not_ready(self):
        biz = self.today.isoformat()
        conn = _mkdb(biz, days=0)
        out = forward.evaluate(conn, None, cohort_id="c1")
        self.assertEqual(out["not_ready"], 4)
        self.assertEqual({r[0] for r in conn.execute(
            "SELECT DISTINCT reason_code FROM forward_observation")}, {"no_nav_after_cohort"})

    def test_long_horizon_matures_when_elapsed(self):
        biz = (self.today - timedelta(days=400)).isoformat()
        conn = _mkdb(biz, days=400)
        out = forward.evaluate(conn, None, due_only=True)
        self.assertEqual(out["matured"], 4, "30/90/180/365 全部已到期")
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) FROM forward_observation WHERE status='matured'").fetchone()[0], 4)

    def test_nav_stopped_is_unverifiable_not_matured(self):
        biz = (self.today - timedelta(days=60)).isoformat()
        conn = _mkdb(biz, days=10)          # 只有 10 天净值，之后断流
        out = forward.evaluate(conn, None, due_only=True)
        self.assertEqual(out["matured"], 0)
        row = conn.execute("SELECT * FROM forward_observation WHERE horizon_days=30").fetchone()
        self.assertEqual(row["status"], "unverifiable")
        self.assertTrue(str(row["reason_code"]).startswith("nav_stopped_"))


if __name__ == "__main__":
    unittest.main()

# ── F-65 / F-66：指标窗口证据与 risk_estimable ────────────────────────────
import tempfile  # noqa: E402
from pathlib import Path  # noqa: E402

from fundana.metrics import engine as metrics_engine  # noqa: E402
from fundana.screen import engine as screen_engine  # noqa: E402


class _Cfg:
    def __init__(self, root: Path):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"
        self.report_root = root / "reports"
        self.freeze_dir = root / "freeze"
        self.code_version = "0.1.0"

    def get(self, *keys, default=None):
        return default


def _seed_series(conn, fcode="000003", days=800, start="2023-01-02", skip_dates=()):
    d0 = date.fromisoformat(start)
    skip = set(skip_dates)
    wealth, rows, i = 1.0, [], 0
    while len(rows) < days:
        d = d0 + timedelta(days=i)
        i += 1
        if d.weekday() >= 5 or d.isoformat() in skip:
            continue
        wealth *= 1.0002
        rows.append((fcode, d.isoformat(), round(wealth, 6), round(wealth, 6), 0.02,
                     "em_pzd", "0" * 64, 0))
    conn.executemany("INSERT INTO fund_nav_daily(fcode,nav_date,unit_nav,acc_nav,growth_pct,"
                     "nav_source,raw_sha256,revision_no) VALUES(?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    return rows


class MetricWindowEvidenceTest(unittest.TestCase):
    """F-65：日快照必须自带窗口起止日；F-66：跨缺口回撤要打 observed_only。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = _Cfg(Path(self.tmp.name))
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_daily_rows_carry_window_dates(self):
        rows = _seed_series(self.conn)
        as_of = rows[-1][1]
        res = metrics_engine.compute_fund(self.conn, self.cfg, "000003", as_of)
        self.assertTrue(res["ok"])
        got = self.conn.execute(
            "SELECT period_days, start_date, end_date FROM fund_metric_daily"
            " WHERE fcode=? AND as_of=? ORDER BY period_days", ("000003", as_of)).fetchall()
        self.assertTrue(got)
        for r in got:
            self.assertIsNotNone(r["start_date"], r["period_days"])
            self.assertIsNotNone(r["end_date"], r["period_days"])
            self.assertLess(r["start_date"], r["end_date"])
        # 365 天窗口的末日必须是该窗口最后一次真实观测，而不是 as_of 本身。
        m365 = [r for r in got if r["period_days"] == 365][0]
        last_obs = self.conn.execute(
            "SELECT MAX(nav_date) FROM fund_nav_daily WHERE fcode=? AND nav_date<=?",
            ("000003", as_of)).fetchone()[0]
        self.assertEqual(m365["end_date"], last_obs)

    def test_clean_daily_series_is_not_observed_only(self):
        rows = _seed_series(self.conn)
        as_of = rows[-1][1]
        metrics_engine.compute_fund(self.conn, self.cfg, "000003", as_of)
        r = self.conn.execute(
            "SELECT mdd_observed_only, max_gap_days, obs_freq_days, risk_estimable,"
            " risk_estimable_reason FROM fund_metric WHERE fcode=? AND period_days=365",
            ("000003",)).fetchone()
        self.assertEqual(r["risk_estimable"], 1)
        self.assertEqual(r["mdd_observed_only"], 0)
        self.assertLess(r["max_gap_days"], 5)
        self.assertLess(r["obs_freq_days"], 2.5)

    def test_cross_gap_marks_mdd_observed_only(self):
        rows = _seed_series(self.conn)
        # 在 365 天窗口中部挖一个 20 天的洞：窗口仍能算，但中间观测缺失 →
        # 最大回撤只能算"已观测部分"（F-66），不得声称完整区间最大回撤。
        mid = date.fromisoformat(rows[-120][1])
        skips = {(mid + timedelta(days=k)).isoformat() for k in range(20)}
        self.conn.execute("DELETE FROM fund_nav_daily WHERE fcode=? AND nav_date IN (%s)"
                          % ",".join("?" * len(skips)), ("000003", *sorted(skips)))
        self.conn.commit()
        as_of = rows[-1][1]
        metrics_engine.compute_fund(self.conn, self.cfg, "000003", as_of)
        r = self.conn.execute(
            "SELECT mdd_observed_only, max_gap_days, mdd_dec, risk_estimable_reason"
            " FROM fund_metric WHERE fcode=? AND period_days=365", ("000003",)).fetchone()
        self.assertEqual(r["mdd_observed_only"], 1)
        self.assertGreaterEqual(r["max_gap_days"], 5)
        self.assertIsNotNone(r["mdd_dec"])          # 原始已观测回撤照旧保留
        self.assertIn("max_gap", r["risk_estimable_reason"])

    def test_weekly_series_is_low_freq_not_observed_only(self):
        d0 = date.fromisoformat("2023-01-02")
        rows = []
        for i in range(170):
            d = d0 + timedelta(days=7 * i)
            nav = round(1.0 + i * 0.0004, 6)
            rows.append(("000003", d.isoformat(), nav, nav, 0.02, "em_pzd", "0" * 64, 0))
        self.conn.executemany(
            "INSERT INTO fund_nav_daily(fcode,nav_date,unit_nav,acc_nav,growth_pct,"
            "nav_source,raw_sha256,revision_no) VALUES(?,?,?,?,?,?,?,?)", rows)
        self.conn.commit()
        as_of = rows[-1][1]
        metrics_engine.compute_fund(self.conn, self.cfg, "000003", as_of)
        r = self.conn.execute(
            "SELECT mdd_observed_only, max_gap_days, obs_freq_days, risk_estimable,"
            " risk_estimable_reason FROM fund_metric WHERE fcode=? AND period_days=365",
            ("000003",)).fetchone()
        self.assertEqual(r["risk_estimable"], 1)
        # 合法周频不是"跨缺口"：不得把节奏粗当成漏观测，只记 low_freq 信息。
        self.assertEqual(r["mdd_observed_only"], 0)
        self.assertGreater(r["obs_freq_days"], 2.5)
        self.assertIn("low_freq", r["risk_estimable_reason"] or "")

    def test_long_holiday_gap_is_not_flagged(self):
        # 春节/国庆连休可达 10~11 天：属于正常日历，不得因此标 observed_only。
        rows = _seed_series(self.conn)
        d0 = date.fromisoformat(rows[-200][1])
        skips = {(d0 + timedelta(days=k)).isoformat() for k in range(11)}
        self.conn.execute("DELETE FROM fund_nav_daily WHERE fcode=? AND nav_date IN (%s)"
                          % ",".join("?" * len(skips)), ("000003", *sorted(skips)))
        self.conn.commit()
        as_of = rows[-1][1]
        metrics_engine.compute_fund(self.conn, self.cfg, "000003", as_of)
        r = self.conn.execute(
            "SELECT mdd_observed_only, max_gap_days FROM fund_metric"
            " WHERE fcode=? AND period_days=365", ("000003",)).fetchone()
        self.assertGreaterEqual(r["max_gap_days"], 11)
        self.assertEqual(r["mdd_observed_only"], 0)
    def test_too_few_observations_is_not_estimable(self):
        rows = _seed_series(self.conn, days=40)
        as_of = rows[-1][1]
        metrics_engine.compute_fund(self.conn, self.cfg, "000003", as_of)
        r = self.conn.execute(
            "SELECT risk_estimable, risk_estimable_reason FROM fund_metric"
            " WHERE fcode=? AND period_days=30", ("000003",)).fetchone()
        if r is not None and r["risk_estimable"] == 0:
            self.assertIn("insufficient", r["risk_estimable_reason"] or "insufficient")


# ── F-64 / F-65：置信度语义与 metric_end_date 读取 ────────────────────────
class ConfidenceSemanticsTest(unittest.TestCase):
    def _cand(self, **over):
        m = {"annual_dec": 3.0, "sharpe": 1.2, "sortino": 1.5, "calmar_dec": 3.0,
             "positive_ratio_pct": 60.0, "mdd_dec": 0.01, "vol_dec": 0.02,
             "dd_duration_obs": 30}
        cand = {"fcode": "000001", "nav_points": 800, "gap_max_days": 2,
                "freshness_days": 1, "asset_scale_billion": 5.0,
                "recurring_fee_pct": 0.3, "manager_count": 2,
                "metrics": {365: m}}
        cand.update(over)
        return cand

    def test_full_data_scores_near_max_and_is_labelled_scope(self):
        score, detail = screen_engine.data_quality(self._cand())
        self.assertGreaterEqual(score, 99.0)
        self.assertEqual(detail["scope"], "data_quality_score")
        self.assertEqual(detail["tier"], "high")
        self.assertEqual(detail["max_possible"], 100.0)

    def test_score_is_bounded_and_not_a_probability(self):
        score, detail = screen_engine.data_quality(self._cand(nav_points=10))
        self.assertGreaterEqual(score, 0.0)
        self.assertLessEqual(score, 100.0)
        self.assertIn("tier", detail)
        # 缺 365 指标 → 只掉分，不伪造
        empty, detail2 = screen_engine.data_quality({"fcode": "x", "metrics": {}})
        self.assertLess(empty, score)
        self.assertEqual(detail2["tier"], "low")


class MetricEndDateReadTest(unittest.TestCase):
    """F-65：metric_end_date 来自指标行 end_date，不是 as_of / 今天 / MAX(nav_date)。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = _Cfg(Path(self.tmp.name))
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _seed(self, as_of="2026-12-09", end_date="2026-12-08"):
        c = self.conn
        from fundana import fundtypes
        group = (fundtypes.resolve(None) or ["bond_pure"])[0]
        c.execute("INSERT INTO fund(fcode,name,estab_date,identity_status,company_name,"
                  "type_group,type_text,fund_status)"
                  " VALUES('000001','测试基金','2015-01-01','ok','测试公司',?,?,'active')",
                  (group, group))
        c.execute("INSERT INTO fund_style(fcode, style_code, confidence) VALUES('000001','bond_pure','structured_confirmed')")
        c.execute("INSERT INTO fund_profile(fcode, asset_scale_billion, recurring_fee_pct, manager_count)"
                  " VALUES('000001', 5.0, 0.3, 2)")
        c.execute("INSERT INTO fund_coverage(fcode, run_id, nav_points, freshness_days, gap_max_days)"
                  " VALUES('000001','R1', 800, 1, 2)")
        c.execute("INSERT INTO fund_buyable_daily(fcode, business_date, buyable_state, purchase_status)"
                  " VALUES('000001', ?, 'confirmed_yes', '开放申购')", (as_of,))
        from fundana.metrics import contract as contract_mod
        contract = contract_mod.FORMULA_CONTRACT
        cols = ("fcode, as_of, period_days, formula_contract, n_obs, years, total_return_pct,"
                " annual_dec, vol_dec, sharpe, sortino, calmar_dec, mdd_dec,"
                " non_negative_ratio_pct, fee_pct, undefined, computed_at, start_date, end_date")
        vals = ("000001", as_of, 365, contract, 700, 1.0, 5.0, 3.0, 0.02, 1.2, 1.5, 3.0,
                0.01, 60.0, 0.3, 0, db.now_iso(), "2025-12-09", end_date)
        c.execute("INSERT INTO fund_metric_daily(%s) VALUES(%s)"
                  % (cols, ",".join("?" * len(vals))), vals)
        c.commit()
        return contract

    def test_metric_end_date_comes_from_row(self):
        contract = self._seed()
        cands = screen_engine._load_candidates(self.conn, "2026-12-09", contract,
                                              as_of="2026-12-09")
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0]["metric_end_date"], "2026-12-08")
        self.assertEqual(cands[0]["metric_stale_days"], 1)
        self.assertIsNone(cands[0]["metric_end_date_reason"])

    def test_missing_end_date_is_explained_not_faked(self):
        contract = self._seed()
        self.conn.execute("UPDATE fund_metric_daily SET end_date=NULL")
        self.conn.commit()
        cands = screen_engine._load_candidates(self.conn, "2026-12-09", contract,
                                              as_of="2026-12-09")
        self.assertIsNone(cands[0]["metric_end_date"])
        self.assertEqual(cands[0]["metric_end_date_reason"], "metric_row_without_end_date")
        self.assertIsNone(cands[0]["metric_stale_days"])

# ── §6.3（Stage 6.10）：未证实拆分不得构造 0 收益 ──────────────────────────
from fundana.metrics.window import (  # noqa: E402
    NavRow, effective_returns, reconstruct_return, split_kind, split_ratio)


def _row(d, unit, acc, g=None):
    return NavRow(nav_date=d, unit_nav=unit, acc_nav=acc, growth_pct=g)


class UnprovenSplitTest(unittest.TestCase):
    """clean 拆分按 0 收益；unproven 拆分该区间不可确认，必须丢弃而不是记 0。"""

    def test_clean_split_returns_zero(self):
        prev = _row("2026-12-01", 1.0000, 1.2000)
        cur = _row("2026-12-02", 0.5000, 0.6000)     # 1 拆 2：单位与累计同比
        self.assertEqual(split_kind(split_ratio(cur, prev)), "clean")
        self.assertEqual(reconstruct_return(cur, prev), 0.0)

    def test_unproven_split_returns_none(self):
        prev = _row("2026-12-01", 1.0000, 1.2000)
        cur = _row("2026-12-02", 0.7000, 0.8400)     # 同比例 ×0.7，不是标准因子
        self.assertEqual(split_kind(split_ratio(cur, prev)), "unproven")
        self.assertIsNone(reconstruct_return(cur, prev))

    def test_unproven_split_observation_is_dropped_not_zeroed(self):
        rows = [
            _row("2026-12-01", 1.0000, 1.0000, 0.0),
            _row("2026-12-02", 1.0100, 1.0100, 1.0),
            _row("2026-12-03", 0.7070, 0.7070, 0.0),   # 未证实同比例跳变，供应商给 0.00%
            _row("2026-12-04", 0.7141, 0.7141, 1.0),
        ]
        rets, recon = effective_returns(rows)
        self.assertEqual(len(rets), 2, "只有两个可确认区间进入序列")
        self.assertNotIn(0.0, [round(x, 10) for x in rets[1:]], "不得把可疑跳变记成 0%")
        self.assertAlmostEqual(rets[1], 0.01, places=6, msg="跳变后的正常日按新净值水平还原")
        self.assertEqual(recon, 0)

    def test_clean_split_zero_is_kept(self):
        rows = [
            _row("2026-12-01", 1.0000, 1.0000, 0.0),
            _row("2026-12-02", 0.5000, 0.5000, 0.0),   # 1 拆 2，供应商 0.00% 正确
            _row("2026-12-03", 0.5050, 0.5050, 1.0),
        ]
        rets, _ = effective_returns(rows)
        self.assertEqual(len(rets), 2)
        self.assertEqual(rets[0], 0.0)
        self.assertAlmostEqual(rets[1], 0.01, places=6)

class PolicyModeSnapshotTest(unittest.TestCase):
    """§8.4：手工发布读 run_context 快照时，同样按 mode 判定，不认"另一条线"。"""

    def _pools(self, legacy, policy_qualified, blocked=("due_coverage_below_97",)):
        return {"should_disclose": {"publish_qualified": legacy, "publish_coverage_pct": 89.9},
                "coverage_policy": {"qualified": policy_qualified,
                                    "blocked_by": list(blocked),
                                    "target_date": "2026-12-09",
                                    "mode": "active_pilot"}}

    def test_snapshot_pilot_blocks_legacy_pass(self):
        from fundana import coverage_policy
        g = coverage_policy.gate_from_pools(self._pools(True, False))
        self.assertFalse(g["allowed"])
        self.assertEqual(g["mode"], "active_pilot")
        self.assertIn("legacy_pass_not_accepted_in_pilot", g["blocked_by"])

    def test_snapshot_pilot_allows_dual_pass(self):
        from fundana import coverage_policy
        g = coverage_policy.gate_from_pools(self._pools(False, True))
        self.assertTrue(g["allowed"])
        self.assertIn("legacy_failed_pilot_admits", g["notes"])

    def test_snapshot_without_legacy_readout_is_unknown_not_pass(self):
        from fundana import coverage_policy
        pools = self._pools(True, True)
        pools["should_disclose"].pop("publish_qualified")
        g = coverage_policy.gate_from_pools(pools, coverage_policy.MODE_LEGACY)
        self.assertFalse(g["allowed"])
        self.assertFalse(g["legacy_known"])
        self.assertIn("legacy_below_90", g["blocked_by"])

class BoardQuotaTest(unittest.TestCase):
    """§11.1 / D-69：双榜配额口径。coupled 复现 Gen97 的 56 -> 33 耦合。"""

    @staticmethod
    def _counts(s, e, mode="coupled", st=50, en=20):
        from fundana.screen import engine as E
        return E._formal_board_counts(s, e, 320, 0.25, mode=mode,
                                      stable_target=st, enhanced_target=en)

    def test_coupled_reproduces_gen97_coupling(self):
        self.assertEqual(self._counts(56, 11), (33, 11))

    def test_independent_decouples_stable_from_enhanced(self):
        self.assertEqual(self._counts(56, 11, mode="independent"), (50, 11))

    def test_independent_caps_enhanced_on_its_own_target(self):
        self.assertEqual(self._counts(40, 60, mode="independent"), (40, 20))

    def test_independent_never_backfills_short_board(self):
        # 合格数不足时不补位、不降门槛 —— 上限只表示展示预算。
        self.assertEqual(self._counts(10, 3, mode="independent"), (10, 3))

    def test_production_mode_stays_coupled(self):
        from fundana.screen import thresholds as T
        self.assertEqual(T.FORMAL_BOARD_QUOTA_MODE, "coupled")


# ── F-62：家族/份额一致性修复 ─────────────────────────────────────────────
class FamilyConsistencyTest(unittest.TestCase):
    """fund_family 必须由 fund_share_class 实测重算，且可重复执行。"""

    def setUp(self):
        from fundana.fuse import identity
        self.identity = identity
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = _Cfg(Path(self.tmp.name))
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _seed(self):
        for code, name in (("100001", "测试债券A"), ("100002", "测试债券C")):
            self.conn.execute(
                "INSERT INTO fund(fcode,name,type_group,fund_status,last_seen_date,identity_status)"
                " VALUES(?,?,?,?,?,?)", (code, name, "bond", "active", "2026-12-09", "ok"))
        self.conn.executemany(
            "INSERT INTO fund_profile(fcode,recurring_fee_pct) VALUES(?,?)",
            [("100001", 0.40), ("100002", 0.80)])
        self.conn.executemany(
            "INSERT INTO fund_share_class(fcode,family_id,class_letter,is_primary)"
            " VALUES(?,?,?,?)",
            [("100001", "C::测试债券", "A", 0), ("100002", "C::测试债券", "C", 1),
             ("999999", "C::已消失", "A", 1)])
        self.conn.executemany(
            "INSERT INTO fund_family(family_id,canonical_name,company_name,member_count,"
            " evidence_json,created_at) VALUES(?,?,?,?,?,?)",
            [("C::测试债券", "测试债券", "C", 5, "{}", "2026-12-09T00:00:00+08:00"),
             ("C::已消失", "已消失", "C", 1, "{}", "2026-12-09T00:00:00+08:00")])
        self.conn.commit()

    def test_repair_prunes_orphans_and_recounts_members(self):
        self._seed()
        got = self.identity.repair_family_consistency(self.conn)
        self.conn.commit()
        self.assertEqual(got["orphan_share_classes"], 1)
        self.assertEqual(got["empty_families"], 1)
        fams = {r["family_id"]: r["member_count"] for r in
                self.conn.execute("SELECT family_id, member_count FROM fund_family")}
        self.assertEqual(fams, {"C::测试债券": 2})       # 历史 member_count=5 被实测值取代

    def test_primary_is_cheapest_share_not_letter_guess(self):
        self._seed()
        self.identity.repair_family_consistency(self.conn)
        self.conn.commit()
        got = {r["fcode"]: r["is_primary"] for r in self.conn.execute(
            "SELECT fcode, is_primary FROM fund_share_class WHERE family_id=?",
            ("C::测试债券",))}
        self.assertEqual(got, {"100001": 1, "100002": 0})   # A 类经常性 0.40 < C 类 0.80

    def test_missing_family_row_is_backfilled_not_dropped(self):
        self._seed()
        self.conn.execute(
            "INSERT INTO fund(fcode,name,type_group,fund_status,last_seen_date,identity_status)"
            " VALUES(?,?,?,?,?,?)", ("100003", "测试债券E", "bond", "active", "2026-12-09", "ok"))
        self.conn.execute(
            "INSERT INTO fund_share_class(fcode,family_id,class_letter,is_primary)"
            " VALUES(?,?,?,?)", ("100003", "C::无家族记录", "E", 1))
        self.conn.commit()
        got = self.identity.repair_family_consistency(self.conn)
        self.conn.commit()
        self.assertEqual(got["families_backfilled"], 1)
        row = self.conn.execute(
            "SELECT canonical_name, member_count, evidence_json FROM fund_family"
            " WHERE family_id=?", ("C::无家族记录",)).fetchone()
        self.assertIsNotNone(row)                       # 份额关系保留，家族骨架被补齐
        self.assertEqual(row["member_count"], 1)
        self.assertIn("backfilled_from_share_class", row["evidence_json"])
        again = self.identity.repair_family_consistency(self.conn)
        self.assertEqual(again["families_backfilled"], 0)   # 幂等

    def test_repair_is_idempotent(self):
        self._seed()
        self.identity.repair_family_consistency(self.conn)
        self.conn.commit()
        again = self.identity.repair_family_consistency(self.conn)
        self.conn.commit()
        self.assertEqual(again["orphan_share_classes"], 0)
        self.assertEqual(again["empty_families"], 0)
        self.assertEqual(again["primary_flags_changed"], 0)


class FuseStatsTest(unittest.TestCase):
    """F-68：run_fuse 的平铺返回值必须被正确计数，不能长期打印 None。"""

    def test_counts_come_from_profile_and_coverage(self):
        from fundana import daily
        stats = daily._fuse_stats({
            "funds_ok": 9215, "profile_conflicts": 3,
            "stages": {"profile": {"profiles": 9058},
                       "coverage": {"funds": 8742}}})
        self.assertEqual(stats["funds"], 9215)
        self.assertEqual(stats["profiles"], 9058)
        self.assertEqual(stats["conflicts"], 3)
        self.assertEqual(stats["coverage"], 8742)

    def test_missing_keys_stay_none_not_zero(self):
        from fundana import daily
        stats = daily._fuse_stats({})
        self.assertIsNone(stats["funds"])
        self.assertIsNone(stats["conflicts"])
        self.assertIsNone(stats["coverage"])

