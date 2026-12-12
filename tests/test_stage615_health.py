"""Stage 6.15 §7.1 / F-96：技术健康与业务健康的分层判据。

真实事故（1.0.24，2026-12-11 21:30）：采集已完成（8,111 只有净值、有效日 12-11、
全量覆盖 92.78%、可发布口径 96.38%），但覆盖证据不合格且没有可等待的披露，
daily 落进 no_effective_nav_date 分支被记成 failed，exit=1 写进调度器心跳；
effective_last_exit() 只认后续 success 才覆盖旧失败，于是容器 healthcheck 从
16:21 起连续 FailingStreak 100+，把"门禁在正常拦截"报成"调度器挂了"。

本文件锁定四条：
* 合法 controlled_skip（门禁拦截/无新有效日/等披露）不算技术故障，但必须计入
  业务阻断的连续窗口数，不能当成发布成功；
* 锁竞争（lock_held）单列 busy，既不是成功也不是故障；
* 真异常（failed / date_conflict / source_failure）继续判技术故障；
* 历史 failed 只做**评估**（evaluated=True + 结论文字），原始 status 与时间不改。
"""
from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path

from fundana import health, ops_health

from tests.test_ops_health import _Cfg, _conn, _now, _ts


class ClassifyTest(unittest.TestCase):
    def test_success_and_controlled_skip_and_failure(self):
        self.assertEqual(health.classify("success")["outcome"], health.SUCCESS)
        skip = health.classify("skipped",
                               notes='{"reason": "coverage_below_publish_threshold"}')
        self.assertEqual(skip["outcome"], health.CONTROLLED_SKIP)
        self.assertFalse(health.technical_fail(skip))
        self.assertTrue(health.is_blocking(skip))
        real = health.classify("failed")
        self.assertEqual(real["outcome"], health.FAILED)
        self.assertTrue(health.technical_fail(real))
        self.assertFalse(health.is_blocking(real))

    def test_lock_held_is_busy(self):
        out = health.classify("locked_out", reason="lock_held")
        self.assertEqual(out["outcome"], health.BUSY)
        self.assertFalse(health.technical_fail(out))
        self.assertFalse(health.is_blocking(out))

    def test_anomaly_reason_stays_failed(self):
        for reason in ("date_conflict", "source_failure", "generation_state_mismatch"):
            self.assertEqual(health.classify("skipped", reason=reason)["outcome"],
                             health.FAILED, reason)

    def test_gate_misrecord_evaluated_without_rewriting_history(self):
        notes = ('{"reason": "no_effective_nav_date", "universe": 8742,'
                 ' "effective_date": "2026-12-11", "effective_coverage_pct": 96.38,'
                 ' "blocked_by": "no_deferral_needed", "min_coverage_pct": 90.0,'
                 ' "by_date": [{"date": "2026-12-11", "funds": 8111, "coverage_pct": 92.78}]}')
        out = health.classify("failed", notes=notes)
        self.assertEqual(out["outcome"], health.CONTROLLED_SKIP)
        self.assertEqual(out["legacy_status"], "failed")   # 历史原样
        self.assertTrue(out["evaluated"])
        self.assertIn("采集已完成", out["evaluation"])

    def test_misrecord_requires_collection_evidence(self):
        out = health.classify("failed", notes='{"reason": "no_effective_nav_date"}')
        self.assertEqual(out["outcome"], health.FAILED)
        self.assertFalse(out["evaluated"])



class DueRiskTest(unittest.TestCase):
    """F-83：宽限期不是"免披露"，到期风险必须可见。"""

    def _row(self, fcode, **kw):
        base = {"fcode": fcode, "in_pool": True, "schedule_class": "lifecycle_pending",
                "due": False, "due_basis": "not_due", "nav_on_date": False,
                "expected_on_date": False, "evidence_kind": "legacy", "usable": False,
                "overdue_candidate": False, "overdue": False, "obs": 0,
                "last_nav_date": None, "estab_date": None, "first_seen_date": None,
                "weekly_stale": False, "excluded_reason": "newly_discovered",
                "evidence_level": "lifecycle_pending", "verified": False,
                "cadence_strength": "weak", "cadence_weekday": None,
                "missed_expected": False, "latest_expected": None,
                "nav_td_since": None, "pool": "bond_all", "pool_reason": "included",
                "schedule_reason": "", "median_gap_td": None,
                "median_gap_natural": None, "share_le3_td": None,
                "share_4_7_td": None, "first_nav_date": None,
                "fund_status": "active", "evidence": None}
        base.update(kw)
        return base

    def test_grace_expiring_exposes_due_after(self):
        from fundana import coverage_policy
        # first_seen 12-08 + 30 天宽限，第 31 天（2027-01-08）才进到期分母；
        # 观察窗 14 天，所以 12-28 这天应该已经能看到它。
        rows = [self._row("A1", first_seen_date="2026-12-08")]
        early = coverage_policy.summarize(rows, "2026-12-11", "2026-12-11")
        self.assertEqual(early["due_risk"]["counts"]["grace_expiring"], 0)
        out = coverage_policy.summarize(rows, "2026-12-28", "2026-12-28")
        risk = out["due_risk"]
        self.assertEqual(risk["counts"]["grace_expiring"], 1)
        self.assertEqual(risk["grace_expiring"][0]["due_after"], "2027-01-08")
        self.assertEqual(risk["grace_expiring"][0]["days_left"], 11)

    def test_no_series_with_establishment_is_due_risk_not_excused(self):
        from fundana import coverage_policy
        rows = [self._row("B1", schedule_class="unknown_schedule",
                          estab_date="2020-05-06", excluded_reason="lifecycle_pending")]
        out = coverage_policy.summarize(rows, "2026-12-11", "2026-12-11")
        risk = out["due_risk"]
        self.assertEqual(risk["counts"]["should_disclose_no_series"], 1)
        self.assertEqual(risk["should_disclose_no_series"][0]["availability"],
                         "NO_VENDOR_NAV_SERIES")
        self.assertIn("D-70", risk["note"])

    def test_future_establishment_is_not_due(self):
        from fundana import coverage_policy
        rows = [self._row("C1", estab_date="2027-01-01")]
        out = coverage_policy.summarize(rows, "2026-12-11", "2026-12-11")
        risk = out["due_risk"]
        self.assertEqual(risk["counts"]["not_yet_effective"], 1)
        self.assertEqual(risk["counts"]["should_disclose_no_series"], 0)

class SnapshotSplitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.cfg = _Cfg(self.tmp)
        self.conn = _conn()

    def _heartbeat(self, **fields):
        path = self.cfg.root / "var" / "state" / "scheduler-heartbeat.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"updated_at": time.time()}
        payload.update(fields)
        path.write_text(json.dumps(payload), encoding="utf-8")

    def _run(self, run_id, status, notes, started=-60.0):
        self.conn.execute(
            "INSERT INTO run(run_id, mode, status, started_at, finished_at, notes)"
            " VALUES(?, 'daily', ?, ?, ?, ?)",
            (run_id, status, _ts(started), _ts(started + 1), notes))
        self.conn.commit()

    def test_controlled_skip_keeps_technical_ok_business_blocked(self):
        for i in range(3):
            self._run("r%d" % i, "skipped",
                      '{"reason": "coverage_below_publish_threshold",'
                      ' "blocked_by": ["due_coverage_below_97"]}',
                      started=-60.0 * (i + 1))
        self._heartbeat(last_outcome="controlled_skip", last_status="skipped",
                        last_reason="coverage_below_publish_threshold", last_exit=0)
        data = ops_health.snapshot(self.conn, self.cfg, now=_now())
        self.assertEqual(data["technical_status"], "ok")
        self.assertEqual(data["business_state"], "blocked")
        self.assertEqual(data["business"]["consecutive_blocked_windows"], 3)
        self.assertIn("due_coverage_below_97", data["business"]["blocked_by"])
        # 技术口径独立于发布面：调度器与最近一轮都不是故障
        self.assertNotEqual(data["checks"]["scheduler"]["status"], "fail")
        self.assertNotEqual(data["checks"]["run"]["status"], "fail")

    def test_running_daily_is_not_a_failure(self):
        """进行中的 daily 既不是技术故障也不算被阻断的窗口。

        2026-12-12 12:58 生产实测：12:56 的 catch-up daily 还在跑（status=running、
        notes 无 reason），技术健康被判成 "最近一轮日更为技术异常（无原因码）"。
        """
        self._run("r1", "running", "types=bond force=False trigger=auto", started=-30.0)
        self.conn.execute("UPDATE run SET finished_at=NULL WHERE run_id='r1'")
        self.conn.commit()
        self._run("r0", "skipped",
                  '{"reason": "coverage_below_publish_threshold"}', started=-3600.0)
        self._heartbeat(last_outcome="pending", last_status="running", last_exit=0)
        data = ops_health.snapshot(self.conn, self.cfg, now=_now())
        self.assertEqual(data["technical_status"], "ok")
        self.assertEqual(data["business"]["consecutive_blocked_windows"], 1)
        self.assertNotEqual(data["business_state"], "anomaly")

    def test_real_failure_fails_technical(self):
        self._run("r1", "failed", '{"reason": "source_failure"}')
        self._heartbeat(last_outcome="failed", last_status="failed",
                        last_reason="source_failure", last_exit=1)
        data = ops_health.snapshot(self.conn, self.cfg, now=_now())
        self.assertEqual(data["technical_status"], "fail")
        self.assertEqual(data["business_state"], "anomaly")
        self.assertIn("技术异常", data["technical"]["detail"])

    def test_business_block_reports_publication_lag(self):
        self.conn.execute("INSERT INTO publication(publication_id, run_id, generation,"
                          " created_at, revision_path, status, nav_as_of)"
                          " VALUES('p1','r1',1,?,'rev/1','committed','2026-11-19')", (_ts(-30),))
        for day in ("2026-11-19", "2026-11-20", "2026-11-23"):
            self.conn.execute("INSERT INTO fund_nav_daily VALUES('000001',?,1.0)", (day,))
        self.conn.commit()
        self._run("r1", "success", "types=bond")
        data = ops_health.snapshot(self.conn, self.cfg, now=_now())
        biz = data["business"]
        self.assertEqual(biz["publication"]["nav_as_of"], "2026-11-19")
        self.assertEqual(biz["latest_nav_date"], "2026-11-23")
        self.assertEqual(biz["published_lag_sessions"], 2)
        self.assertIsNotNone(biz["published_lag_days"])

    def test_legacy_heartbeat_uses_db_classification(self):
        # 旧心跳只有 last_exit=1，但库内那一轮是受控跳过 → 技术健康
        self._run("r1", "skipped",
                  '{"reason": "coverage_below_publish_threshold",'
                  ' "blocked_by": ["due_coverage_below_97"]}')
        self._heartbeat(last_exit=1)
        data = ops_health.snapshot(self.conn, self.cfg, now=_now())
        self.assertEqual(data["technical_status"], "ok")
        self.assertEqual(data["checks"]["scheduler"]["heartbeat"]["last_outcome"],
                         health.CONTROLLED_SKIP)