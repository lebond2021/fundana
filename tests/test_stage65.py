"""Stage 6.5 §三～§八 的回归：F-37 有效日下界、F-42 采集/发布资格分离、
F-39 行级日期证据、F-44 指标失效与撤源归档。

这些用例对应真实生产事故（2026-12-09 21:30，run 20261209T213002-daily-c27253）：
12-09 覆盖 88.19% 不达 90% → 退到 12-04（94.47%）→ 重算 25,179 条历史指标 →
生成错误的正式筛选轮 → 只靠 publication_older_than_current 拦下发布。所以每个
用例都是"事故形态"的最小复现，不是抽象工具函数的单元测试。
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from fundana import collect, db, universe
from fundana.daily import PENDING_DISCLOSURE_FLOOR, pending_disclosure_decision
from fundana.metrics import consistency


class Stage65Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cfg = StubCfg(self.root)
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _fund(self, code="000001", **kw):
        cols = {"fcode": code, "name": code, "type_group": "bond",
                "identity_status": "ok", "fund_status": "active",
                "estab_date": "2015-01-01", "first_seen_date": "2020-01-01"}
        cols.update(kw)
        self.conn.execute("INSERT INTO fund(%s) VALUES(%s)"
                          % (",".join(cols), ",".join("?" * len(cols))),
                          tuple(cols.values()))

    def _nav(self, code, d, v=1.0, ev=None):
        self.conn.execute(
            "INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, acc_nav, growth_pct,"
            " nav_source, date_evidence) VALUES(?,?,?,?,?,?,?)",
            (code, d, v, v, 0.0, "em_b1", ev))

    def _metric(self, code, end_date, *, period=273, contract="s65", sig="sig0"):
        self.conn.execute(
            "INSERT INTO fund_metric(fcode, period_days, formula_contract, nav_sig,"
            " end_date, n_obs, computed_at) VALUES(?,?,?,?,?,?,?)",
            (code, period, contract, sig, end_date, 10, db.now_iso()))


class StubCfg:
    """最小 config：只提供 db/raw/reports 路径与 get()。"""

    def __init__(self, root: Path):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"
        self.report_root = root / "reports"
        self.freeze_dir = root / "freeze"
        self.code_version = "0.1.0"

    def get(self, *keys, default=None):
        return default


class EffectiveDateGuardTest(Stage65Base):
    """F-37：候选有效净值日不得早于已发布 nav_as_of。"""

    def _by_date(self):
        return [
            {"date": "2026-12-09", "funds": 7710, "coverage_pct": 88.19},
            {"date": "2026-12-08", "funds": 7779, "coverage_pct": 89.0},
            {"date": "2026-12-04", "funds": 8259, "coverage_pct": 94.47},
        ]

    def test_incident_shape_picks_nothing_instead_of_falling_back(self):
        # 事故形态：12-09 不达标 → 旧实现在这里返回 12-04 并重算历史指标。
        got = universe._effective(self._by_date(), 8742, 0.90,
                                  not_before="2026-12-08")
        self.assertIsNone(got)

    def test_older_date_never_wins_even_with_higher_coverage(self):
        got = universe._effective(self._by_date(), 8742, 0.80,
                                  not_before="2026-12-08")
        self.assertEqual(got["date"], "2026-12-09")

    def test_newer_qualified_date_wins(self):
        rows = [{"date": "2026-12-09", "funds": 8500, "coverage_pct": 97.2},
                {"date": "2026-12-08", "funds": 7779, "coverage_pct": 89.0}]
        got = universe._effective(rows, 8742, 0.90, not_before="2026-12-08")
        self.assertEqual(got["date"], "2026-12-09")

    def test_no_lower_bound_keeps_legacy_behaviour(self):
        got = universe._effective(self._by_date(), 8742, 0.90, not_before=None)
        self.assertEqual(got["date"], "2026-12-04")


def _ctx(by_date, *, not_before="2026-12-08", universe_size=8742, need_pct=90.0,
         effective_date=None, effective_coverage_pct=None):
    return {
        "min_coverage_pct": need_pct,
        "not_before": not_before,
        "universe": universe_size,
        "coverage_report": {"should_disclose": {
            "by_date": by_date,
            "effective_date": effective_date,
            "effective_coverage_pct": effective_coverage_pct,
        }},
    }


class PendingDisclosureTest(unittest.TestCase):
    """F-42 方案 D：不够门槛 ≠ 可以退到更旧日期，而是等下一个窗口。"""

    SNAP_OK = {"verdict": "normal", "written": 7710}

    def test_incident_defers_and_keeps_publication(self):
        by_date = [{"date": "2026-12-09", "funds": 7710, "coverage_pct": 88.19}]
        res = pending_disclosure_decision(_ctx(by_date), self.SNAP_OK, "2026-12-08")
        self.assertTrue(res["defer"])
        self.assertEqual(res["blocked_by"], "coverage_below_publish_threshold")
        self.assertEqual(res["published_nav_as_of"], "2026-12-08")
        self.assertEqual(res["candidate_date"], "2026-12-09")
        self.assertEqual(res["pending_floor_pct"], 50.0)

    def test_no_candidate_at_or_after_published_defers_instead_of_rolling_back(self):
        by_date = [{"date": "2026-12-04", "funds": 8259, "coverage_pct": 94.47}]
        res = pending_disclosure_decision(_ctx(by_date), self.SNAP_OK, "2026-12-08")
        self.assertTrue(res["defer"])
        self.assertEqual(res["blocked_by"], "no_candidate_at_or_after_published")
        self.assertIsNone(res["candidate_date"])

    def test_collapse_below_half_is_a_real_failure(self):
        by_date = [{"date": "2026-12-09", "funds": 1200, "coverage_pct": 13.7}]
        res = pending_disclosure_decision(_ctx(by_date), self.SNAP_OK, "2026-12-08")
        self.assertFalse(res["defer"])
        self.assertEqual(res["blocked_by"], "coverage_below_pending_floor")

    def test_unhealthy_snapshot_is_not_a_disclosure_wait(self):
        by_date = [{"date": "2026-12-09", "funds": 7710, "coverage_pct": 88.19}]
        res = pending_disclosure_decision(
            _ctx(by_date), {"verdict": "suspect", "written": 0}, "2026-12-08")
        self.assertFalse(res["defer"])
        self.assertEqual(res["blocked_by"], "snapshot_unhealthy")

    def test_floor_is_configurable(self):
        by_date = [{"date": "2026-12-09", "funds": 4000, "coverage_pct": 45.78}]
        res = pending_disclosure_decision(_ctx(by_date), self.SNAP_OK, "2026-12-08",
                                          floor=0.40)
        self.assertTrue(res["defer"])
        self.assertEqual(res["blocked_by"], "coverage_below_publish_threshold")
        res2 = pending_disclosure_decision(_ctx(by_date), self.SNAP_OK, "2026-12-08",
                                          floor=0.60)
        self.assertFalse(res2["defer"])

    def test_default_floor_constant(self):
        self.assertAlmostEqual(PENDING_DISCLOSURE_FLOOR, 0.50)

    def test_qualified_date_means_no_deferral(self):
        # 只验证"日期已判定合格 → 不再走等待披露"这一分支。日期本身合格与否
        # 由 universe 用**应披露池全量**分母决定（P0-1），eligible 只做诊断。
        by_date = [{"date": "2026-12-09", "funds": 7708, "coverage_pct": 88.17,
                    "eligible": 8525, "coverage_pct_eligible": 90.42}]
        res = pending_disclosure_decision(
            _ctx(by_date, effective_date="2026-12-09", effective_coverage_pct=90.42),
            self.SNAP_OK, "2026-12-08")
        self.assertFalse(res["defer"])
        self.assertEqual(res["blocked_by"], "no_deferral_needed")
        self.assertEqual(res["effective_date"], "2026-12-09")

    def test_full_pool_denominator_decides_the_floor(self):
        # P0-1：判定同源用应披露池全量。全量 88%（eligible 90.4%）仍算"未披露完"，
        # 只等待、不放行；全量跌到 45% 才是真实数据故障。
        by_date = [{"date": "2026-12-09", "funds": 7708, "coverage_pct": 88.0,
                    "eligible": 8525, "coverage_pct_eligible": 90.42}]
        res = pending_disclosure_decision(_ctx(by_date), self.SNAP_OK, "2026-12-08")
        self.assertTrue(res["defer"])
        self.assertEqual(res["blocked_by"], "coverage_below_publish_threshold")
        self.assertAlmostEqual(res["candidate_coverage_pct"], 88.0, places=2)

        low = [{"date": "2026-12-09", "funds": 4000, "coverage_pct": 45.0,
                "eligible": 8888, "coverage_pct_eligible": 45.0}]
        res = pending_disclosure_decision(_ctx(low), self.SNAP_OK, "2026-12-08")
        self.assertFalse(res["defer"])
        self.assertEqual(res["blocked_by"], "coverage_below_pending_floor")


class RowDateEvidenceTest(Stage65Base):
    """F-39 §5.1：三连平盘在响应上完全同形，不能凭数值确认日期。"""

    def test_flat_triple_is_unproven(self):
        # 基金 A 已披露今日净值、且今日/昨日/前日同值；基金 B 尚未披露、上游仍给旧值。
        # 同一份响应里两者都是 cur==prev==base，无法区分 → 一律 unproven。
        self.assertEqual(collect.row_date_evidence(1.0, 1.0, 1.0), "flat_unproven")

    def test_value_change_is_proven(self):
        self.assertEqual(collect.row_date_evidence(1.0010, 1.0000, 1.0000), "change")

    def test_laggard_with_prev_differs_is_not_evidence(self):
        # cur==base 且 prev!=base ⇒ 这只明显还没披露（调用方会直接跳过它）。
        self.assertEqual(collect.row_date_evidence(1.0, 1.0, 0.99),
                         "unproven_no_reference")

    def test_new_fund_without_reference(self):
        self.assertEqual(collect.row_date_evidence(1.0, None, None),
                         "unproven_no_reference")

    def test_evidence_block_ratios(self):
        self._fund("000001")
        self._fund("000002")
        self._nav("000001", "2026-12-09", 1.0, "change")
        self._nav("000002", "2026-12-09", 1.0, "flat_unproven")
        blk = universe._evidence_block(self.conn, "2026-12-09")
        self.assertTrue(blk["available"])
        self.assertEqual(blk["proven"], 1)
        self.assertEqual(blk["unproven"], 1)
        self.assertEqual(blk["unproven_ratio"], 0.5)

    def test_legacy_rows_are_separated_not_counted_as_proven(self):
        self._fund("000001")
        self._nav("000001", "2026-12-09", 1.0, None)
        blk = universe._evidence_block(self.conn, "2026-12-09")
        self.assertEqual(blk["unproven"], 0)
        self.assertEqual(blk["legacy"], 1)

    def test_missing_column_reports_unavailable(self):
        blk = universe._evidence_block(self.conn, None)
        self.assertFalse(blk["available"])


class MetricInvalidationTest(Stage65Base):
    """F-44：撤源之后指标必须失效（归档+重算），不能继续被筛选/API 读。"""

    def test_missing_input_row_is_detected(self):
        self._fund("000001")
        self._nav("000001", "2026-12-08", 1.0)
        self._metric("000001", "2026-12-09")
        rows = consistency.missing_input_rows(self.conn)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["reason"], "input_row_missing")

    def test_valid_metric_is_not_flagged(self):
        self._fund("000001")
        self._nav("000001", "2026-12-08", 1.0)
        self._metric("000001", "2026-12-08")
        self.assertEqual(consistency.missing_input_rows(self.conn), [])

    def test_archive_moves_row_and_keeps_history(self):
        self._fund("000001")
        self._metric("000001", "2026-12-09")
        moved = consistency.archive(self.conn, consistency.missing_input_rows(self.conn))
        self.assertEqual(moved, 1)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM fund_metric").fetchone()[0], 0)
        arch = self.conn.execute(
            "SELECT fcode, period_days, end_date, invalid_reason FROM fund_metric_invalid"
        ).fetchone()
        self.assertEqual(tuple(arch), ("000001", 273, "2026-12-09", "input_row_missing"))

    def test_sig_mismatch_detected_when_series_changed(self):
        self._fund("000001")
        for d, v in (("2026-12-01", 1.0), ("2026-12-02", 1.01), ("2026-12-08", 1.02)):
            self._nav("000001", d, v)
        self._metric("000001", "2026-12-08", sig="deadbeef")
        rows = consistency.sig_mismatch_rows(self.conn, ["000001"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["reason"], "nav_sig_mismatch")

    def test_sweep_archives_and_reports(self):
        self._fund("000001")
        self._nav("000001", "2026-12-08", 1.0)
        self._metric("000001", "2026-12-09")
        res = consistency.sweep(self.conn, self.cfg, as_of="2026-12-08")
        self.assertEqual(res["stale"], 1)
        self.assertEqual(res["archived"], 1)
        self.assertEqual(res["by_reason"], {"input_row_missing": 1})
        self.assertEqual(consistency.missing_input_rows(self.conn), [])

    def test_sweep_is_idempotent(self):
        self._fund("000001")
        self._metric("000001", "2026-12-09")
        consistency.sweep(self.conn, self.cfg, as_of="2026-12-08")
        res2 = consistency.sweep(self.conn, self.cfg, as_of="2026-12-08")
        self.assertEqual(res2["stale"], 0)
        self.assertEqual(res2["archived"], 0)


if __name__ == "__main__":
    unittest.main()


class LabelGuardTest(Stage65Base):
    """F-39 §5.3：标签不等于业务日时不能一律放行。"""

    def _rows(self, n=60, unit=1.0010, prev=1.0000):
        return [{"code": "0000%02d" % (i % 100), "unit_nav": unit, "prev_unit_nav": prev}
                for i in range(n)]

    def test_future_label_is_rejected_outright(self):
        # 上游给了明天的标签：任何情况下都不许按它写净值。
        got = collect._snapshot_write_verdict(self.conn, ["2026-12-10", "2026-12-09"],
                                              self._rows(), "2026-12-09")
        self.assertEqual(got["verdict"], "future_label")
        self.assertEqual(got["reason"], "label_ahead_of_business_date")

    def test_previous_day_label_still_needs_the_cross_check(self):
        # 标签声称 12-08，参照日是 showday[1]=12-07；cur 全是 12-07 的值 →
        # 等于"标签超前一天"，不能写。
        for i in range(60):
            code = "0000%02d" % (i % 100)
            self._nav(code, "2026-12-07", 1.0000)
        rows = self._rows(60, unit=1.0000, prev=0.9990)
        got = collect._snapshot_write_verdict(self.conn, ["2026-12-08", "2026-12-07"],
                                              rows, "2026-12-09")
        self.assertEqual(got["verdict"], "suspect")
        self.assertEqual(got["reason"], "labels_ahead_of_values")

    def test_previous_day_label_with_unusable_reference_is_unverified(self):
        # 参照日没有正式净值 → 写得到过去日期，但证据只到"未验证"，逐行标 unproven。
        got = collect._snapshot_write_verdict(self.conn, ["2026-12-08", "2026-12-07"],
                                              self._rows(), "2026-12-09")
        self.assertEqual(got["verdict"], "normal")
        self.assertEqual(got["reason"], "label_previous_day_unverified")

    def test_previous_day_label_with_matching_values_is_normal(self):
        for i in range(60):
            code = "0000%02d" % (i % 100)
            self._nav(code, "2026-12-08", 1.0000)
        rows = self._rows(60, unit=1.0010, prev=1.0000)
        got = collect._snapshot_write_verdict(self.conn, ["2026-12-09", "2026-12-08"],
                                              rows, "2026-12-10")
        self.assertEqual(got["verdict"], "normal")
        self.assertEqual(got["reason"], "labels_match_values_previous_day")

    def test_previous_day_label_without_reference_date_writes_but_is_marked(self):
        got = collect._snapshot_write_verdict(self.conn, ["2026-12-08"],
                                              self._rows(), "2026-12-09")
        self.assertEqual(got["verdict"], "normal")
        self.assertEqual(got["reason"], "label_previous_day_unverified")

