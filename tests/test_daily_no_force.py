"""不带 --force 的正常分支：controlled_skip 判定（m04639 验收第 18 条）。

跳过只有在"有效净值日没前进 且 指标已跟上"时才允许；任何一项不满足都必须
继续跑，不能被 skip 掩盖。
"""
from __future__ import annotations

import unittest

from fundana.daily import skip_decision, snapshot_skip_decision


class SnapshotGuardTest(unittest.TestCase):
    """F-39：标签未验证时整轮延后，不得用 showday[1] 顶替继续跑。"""

    def test_verified_label_continues(self):
        self.assertIsNone(snapshot_skip_decision({"write_policy": "label_verified"}))

    def test_suspect_label_defers(self):
        d = snapshot_skip_decision(
            {"write_policy": "deferred_unverified_label", "verdict": "suspect",
             "verdict_reason": "labels_ahead_of_values", "verdict_cur_ratio": 1.0,
             "verdict_prev_ratio": 0.2949, "verdict_sample": 7762,
             "deferred_rows": 8703, "showday": ["2026-12-09", "2026-12-08"],
             "nav_date": "2026-12-08", "raw_sha256": "a" * 64},
            nav_date="2026-12-08")
        self.assertEqual(d["reason"], "unverified_snapshot_label")
        self.assertEqual(d["verdict"], "suspect")
        self.assertEqual(d["deferred_rows"], 8703)
        self.assertEqual(d["nav_date"], "2026-12-08")
        self.assertEqual(d["showday"], ["2026-12-09", "2026-12-08"])

    def test_unknown_label_defers(self):
        d = snapshot_skip_decision(
            {"write_policy": "deferred_unverified_label", "verdict": "unknown",
             "verdict_reason": "ambiguous_mixed_disclosure", "deferred_rows": 8703})
        self.assertEqual(d["verdict"], "unknown")
        self.assertEqual(d["reason"], "unverified_snapshot_label")

    def test_missing_policy_defers_conservatively(self):
        self.assertEqual(snapshot_skip_decision({})["reason"],
                         "unverified_snapshot_label")


class SkipDecisionTest(unittest.TestCase):
    def test_force_never_skips(self):
        skip, reason = skip_decision(as_of="2026-12-07", prev_max="2026-12-07",
                                     prev_effective="2026-12-07",
                                     metric_current_pct=99.0, force=True)
        self.assertFalse(skip)
        self.assertEqual(reason, "force")

    def test_first_run_never_skips(self):
        skip, reason = skip_decision(as_of="2026-12-07", prev_max=None,
                                     prev_effective=None, metric_current_pct=99.0)
        self.assertFalse(skip)
        self.assertEqual(reason, "no_prev_max")

    def test_new_effective_date_runs(self):
        skip, reason = skip_decision(as_of="2026-12-08", prev_max="2026-12-07",
                                     prev_effective="2026-12-07", metric_current_pct=99.0)
        self.assertFalse(skip)
        self.assertEqual(reason, "new_effective_date")

    def test_same_effective_date_skips_when_metrics_current(self):
        skip, reason = skip_decision(as_of="2026-12-07", prev_max="2026-12-07",
                                     prev_effective="2026-12-07", metric_current_pct=92.6)
        self.assertTrue(skip)
        self.assertEqual(reason, "no_new_effective_date")

    def test_metrics_behind_keeps_running(self):
        skip, reason = skip_decision(as_of="2026-12-07", prev_max="2026-12-07",
                                     prev_effective="2026-12-07", metric_current_pct=61.0)
        self.assertFalse(skip)
        self.assertEqual(reason, "metric_below_threshold")

    def test_missing_metric_keeps_running(self):
        skip, reason = skip_decision(as_of="2026-12-07", prev_max="2026-12-07",
                                     prev_effective="2026-12-07", metric_current_pct=None)
        self.assertFalse(skip)
        self.assertEqual(reason, "no_metric")

    def test_no_effective_nav_date_keeps_running(self):
        skip, reason = skip_decision(as_of=None, prev_max="2026-12-07",
                                     prev_effective="2026-12-07", metric_current_pct=99.0)
        self.assertFalse(skip)
        self.assertEqual(reason, "new_effective_date")

    def test_scope_coverage_below_threshold_keeps_running(self):
        """F-30 第一层：同有效日但发布口径覆盖不足时必须继续采集。"""
        skip, reason = skip_decision(as_of="2026-12-07", prev_max="2026-12-07",
                                     prev_effective="2026-12-07",
                                     metric_current_pct=99.0,
                                     scope_coverage_pct=88.77, min_scope_pct=90.0)
        self.assertFalse(skip)
        self.assertEqual(reason, "scope_coverage_below_threshold")

    def test_scope_coverage_uses_publish_denominator(self):
        """同一有效日、发布口径 91.18% → 可以跳过（不再被快照分母 88.77% 干扰）。"""
        skip, reason = skip_decision(as_of="2026-12-07", prev_max="2026-12-07",
                                     prev_effective="2026-12-07",
                                     metric_current_pct=95.0,
                                     scope_coverage_pct=91.18, min_scope_pct=90.0)
        self.assertTrue(skip)
        self.assertEqual(reason, "no_new_effective_date")

    def test_threshold_is_configurable(self):
        skip, _ = skip_decision(as_of="2026-12-07", prev_max="2026-12-07",
                                prev_effective="2026-12-07", metric_current_pct=95.0,
                                min_metric_pct=97.0)
        self.assertFalse(skip)


if __name__ == "__main__":
    unittest.main()


class PreviousEffectiveDateTest(unittest.TestCase):
    """F-30 第一层：上一轮有效净值日必须取发布口径，不能取全宇宙 freshness 估算。

    生产实测（2026-12-09）：MAX(nav_date)=2026-12-08，但
    freshness.effective_nav_date 在全活跃宇宙 8,770 只上只算到 2026-12-04
    （12-08 覆盖 88.70% < 90%），导致 skip 分支永不进入、同一净值日重复发布。
    """

    def test_prefers_published_context(self):
        from unittest import mock
        from fundana import daily as daily_mod

        conn = object()
        with mock.patch.object(daily_mod.runcontext, "latest_published",
                               return_value={"nav_as_of": "2026-12-08"}), \
             mock.patch.object(daily_mod.freshness, "effective_nav_date",
                               return_value="2026-12-04"):
            got = daily_mod.previous_effective_date(conn, ["bond"], "2026-12-08")
        self.assertEqual(got, ("2026-12-08", "run_context"))

    def test_falls_back_to_freshness_without_context(self):
        from unittest import mock
        from fundana import daily as daily_mod

        with mock.patch.object(daily_mod.runcontext, "latest_published", return_value=None), \
             mock.patch.object(daily_mod.freshness, "effective_nav_date",
                               return_value="2026-12-04"):
            got = daily_mod.previous_effective_date(object(), ["bond"], "2026-12-08")
        self.assertEqual(got, ("2026-12-04", "freshness"))

    def test_no_data(self):
        from unittest import mock
        from fundana import daily as daily_mod

        with mock.patch.object(daily_mod.runcontext, "latest_published", return_value=None):
            got = daily_mod.previous_effective_date(object(), ["bond"], None)
        self.assertEqual(got, (None, "no_data"))

    def test_same_published_date_skips_even_if_freshness_lags(self):
        # 发布口径 12-08 == 本轮 as_of → 没有新有效日；全宇宙覆盖率不足只影响
        # 采集是否继续，不该把同一净值日再发布一次（scope 覆盖率由 run_context 提供）。
        skip, reason = skip_decision(as_of="2026-12-08", prev_max="2026-12-08",
                                     prev_effective="2026-12-08",
                                     metric_current_pct=96.46,
                                     scope_coverage_pct=91.18, min_scope_pct=90.0)
        self.assertTrue(skip)
        self.assertEqual(reason, "no_new_effective_date")

    def test_scope_coverage_below_threshold_keeps_collecting(self):
        skip, reason = skip_decision(as_of="2026-12-08", prev_max="2026-12-08",
                                     prev_effective="2026-12-08",
                                     metric_current_pct=96.46,
                                     scope_coverage_pct=88.70, min_scope_pct=90.0)
        self.assertFalse(skip)
        self.assertEqual(reason, "scope_coverage_below_threshold")



class SameDayRevisionTest(unittest.TestCase):
    """F-30 第一层：同日真实修订不能被 controlled_skip 吞掉（Stage 6.4 §九）。

    rc27 回放里第二轮能发布 gen96 是因为输入指纹变了；但若第一层只看
    "有效日没前进 + 指标跟上了"就 skip，同日修订（fund_nav_revision 有
    detected_at 晚于上次发布）会被静默丢掉。这里把它挡回继续跑。
    """

    def test_same_day_revision_blocks_skip(self):
        skip, reason = skip_decision(
            as_of="2026-12-08", prev_max="2026-12-08", prev_effective="2026-12-08",
            metric_current_pct=99.0, scope_coverage_pct=91.2, same_day_revisions=7)
        self.assertFalse(skip)
        self.assertEqual(reason, "same_day_revision")

    def test_no_revision_still_skips(self):
        skip, reason = skip_decision(
            as_of="2026-12-08", prev_max="2026-12-08", prev_effective="2026-12-08",
            metric_current_pct=99.0, scope_coverage_pct=91.2, same_day_revisions=0)
        self.assertTrue(skip)
        self.assertEqual(reason, "no_new_effective_date")

    def test_revision_count_uses_detected_at_after_last_publication(self):
        import sqlite3
        from fundana import daily as daily_mod

        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE publication(publication_id TEXT, generation INTEGER,"
                     " status TEXT, created_at TEXT)")
        conn.execute("CREATE TABLE fund_nav_revision(fcode TEXT, nav_date TEXT,"
                     " detected_at TEXT)")
        conn.execute("INSERT INTO publication VALUES('p1', 5, 'committed',"
                     " '2026-12-09T07:38:29+08:00')")
        conn.execute("INSERT INTO fund_nav_revision VALUES"
                     "('000003','2026-12-08','2026-12-09T07:00:00+08:00'),"
                     "('000004','2026-12-08','2026-12-09T08:00:00+08:00'),"
                     "('000005','2026-12-07','2026-12-09T08:00:00+08:00')")
        self.assertEqual(daily_mod._same_day_revision_count(conn, "2026-12-08"), 1)
        # 表不存在（老库/测试桩）按 0 处理，不抛异常
        self.assertEqual(daily_mod._same_day_revision_count(sqlite3.connect(":memory:"),
                                                            "2026-12-08"), 0)

