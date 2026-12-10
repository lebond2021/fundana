"""Stage 6.7 回归：证据继承边界、未证实行不得进入历史指标、
缺口基金选择（TX-01 试点范围）与连续窗口停滞告警。

对应用户 m14193 的 §6.3 / §6.4 / §7.1 / §九。
"""
from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from fundana import collect, db, lock as lock_mod, navfusion, ops_health
from fundana.metrics import engine as metrics_engine


class StubCfg:
    def __init__(self, root: Path):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"
        self.report_root = root / "reports"
        self.freeze_dir = root / "freeze"
        self.code_version = "0.1.0"

    def get(self, *keys, default=None):
        return default


class Base(unittest.TestCase):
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


class EvidenceInheritanceTest(Base):
    """§6.3：证据只升不降，但继承必须以"同一观测值"为前提。"""

    def _payload(self, code, d, v, ev):
        return [(code, d, v, v, 0.0, "em_b1", "s" * 64, 0, ev)]

    def test_same_value_keeps_provider_dated(self):
        self._nav("000001", "2026-12-09", 1.0, "provider_dated")
        collect.write_nav_payload(
            self.conn, self._payload("000001", "2026-12-09", 1.0, "flat_unproven"),
            has_evidence=True)
        ev = self.conn.execute(
            "SELECT date_evidence FROM fund_nav_daily WHERE fcode='000001'").fetchone()[0]
        self.assertEqual(ev, "provider_dated")

    def test_revised_value_drops_provider_dated(self):
        # 同一天净值被修订：旧 provider_dated 是针对旧数值的证据，不能顺延。
        self._nav("000001", "2026-12-09", 1.0, "provider_dated")
        collect.write_nav_payload(
            self.conn, self._payload("000001", "2026-12-09", 1.05, "flat_unproven"),
            has_evidence=True)
        row = self.conn.execute(
            "SELECT unit_nav, date_evidence FROM fund_nav_daily WHERE fcode='000001'"
        ).fetchone()
        self.assertAlmostEqual(row[0], 1.05)
        self.assertEqual(row[1], "flat_unproven")

    def test_weak_row_can_be_upgraded(self):
        self._nav("000001", "2026-12-09", 1.0, "flat_unproven")
        collect.write_nav_payload(
            self.conn, self._payload("000001", "2026-12-09", 1.0, "provider_dated"),
            has_evidence=True)
        ev = self.conn.execute(
            "SELECT date_evidence FROM fund_nav_daily WHERE fcode='000001'").fetchone()[0]
        self.assertEqual(ev, "provider_dated")

    def test_legacy_null_stays_null_when_rewritten_as_weak(self):
        # NULL（0053 之前的历史行）被弱证据重写时按新证据记账，不当成高等级证据。
        self._nav("000001", "2026-12-09", 1.0, None)
        collect.write_nav_payload(
            self.conn, self._payload("000001", "2026-12-09", 1.0, "unproven_no_reference"),
            has_evidence=True)
        ev = self.conn.execute(
            "SELECT date_evidence FROM fund_nav_daily WHERE fcode='000001'").fetchone()[0]
        self.assertEqual(ev, "unproven_no_reference")


class MetricSeriesEvidenceTest(Base):
    """§6.4：未证实行日期一变旧，不得自动变成可信历史净值。"""

    def test_unproven_history_is_excluded(self):
        self._fund("000001")
        self._nav("000001", "2026-12-08", 1.0, None)
        self._nav("000001", "2026-12-09", 1.02, "flat_unproven")
        self._nav("000001", "2026-12-10", 1.03, None)
        rows = metrics_engine.load_series(self.conn, "000001", "2026-12-10")
        self.assertEqual([r.nav_date for r in rows], ["2026-12-08", "2026-12-10"])

    def test_legacy_null_rows_are_kept(self):
        self._fund("000001")
        self._nav("000001", "2026-12-08", 1.0, None)
        self._nav("000001", "2026-12-09", 1.02, None)
        rows = metrics_engine.load_series(self.conn, "000001", "2026-12-09")
        self.assertEqual(len(rows), 2)

    def test_provider_dated_rows_are_kept(self):
        self._fund("000001")
        self._nav("000001", "2026-12-08", 1.0, "change")
        self._nav("000001", "2026-12-09", 1.02, "provider_dated")
        rows = metrics_engine.load_series(self.conn, "000001", "2026-12-09")
        self.assertEqual(len(rows), 2)


class SelectMissingTest(Base):
    """§7.1：试点范围只挑"最近还在披露、目标日确实没有净值"的基金。"""

    def _series(self, code, days, value=1.0, end="2026-12-08"):
        from datetime import date, timedelta
        d = date.fromisoformat(end)
        for i in range(days):
            day = d - timedelta(days=i)
            self.conn.execute(
                "INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, acc_nav, growth_pct,"
                " nav_source) VALUES(?,?,?,?,?,?)",
                (code, day.isoformat(), value + i * 0.001, value, 0.0, "em_pzd"))

    def test_daily_discloser_without_target_day_is_selected(self):
        self._fund("000001")
        self._series("000001", 30)
        got = navfusion.select_missing(self.conn, self.cfg, "2026-12-09", limit=10)
        self.assertEqual(got, ["000001"])

    def test_stopped_discloser_is_not_selected(self):
        # 三个月没更新：不是"目标日缺口"，是停更/生命周期问题，补当日净值没有意义。
        self._fund("000001")
        self._series("000001", 30, end="2026-09-01")
        got = navfusion.select_missing(self.conn, self.cfg, "2026-12-09", limit=10)
        self.assertEqual(got, [])

    def test_sparse_and_unknown_are_not_selected(self):
        self._fund("000001")          # 稀疏：只有 8 条
        self._series("000001", 8)
        self._fund("000002")          # 从无净值
        got = navfusion.select_missing(self.conn, self.cfg, "2026-12-09", limit=10)
        self.assertEqual(got, [])

    def test_fund_with_target_day_is_not_selected(self):
        self._fund("000001")
        self._series("000001", 30)
        self._nav("000001", "2026-12-09", 1.5, "change")
        got = navfusion.select_missing(self.conn, self.cfg, "2026-12-09", limit=10)
        self.assertEqual(got, [])


class StallBlockTest(Base):
    """§九：连续窗口没有成功时必须明说卡了多久、卡在哪。"""

    def _run(self, run_id, status, notes, started):
        self.conn.execute(
            "INSERT INTO run(run_id, mode, started_at, finished_at, status, config_hash,"
            " code_version, notes, heartbeat_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (run_id, "daily", started, started, status, "h", "0.1.0", notes, started))
        self.conn.commit()

    def test_three_skips_then_warn(self):
        self._run("r4", "skipped", '{"reason":"coverage_below_publish_threshold"}',
                  "2026-12-10T12:44:19+08:00")
        self._run("r3", "skipped", '{"reason":"no_new_effective_date"}',
                  "2026-12-10T08:00:34+08:00")
        self._run("r2", "failed", "publish_exception", "2026-12-09T21:30:02+08:00")
        self._run("r1", "success", "types=bond force=False trigger=auto",
                  "2026-12-09T07:30:01+08:00")
        got = ops_health._stall_block(self.conn, datetime.now(db.CN))
        self.assertEqual(got["status"], "warn")
        self.assertEqual(got["consecutive_windows"], 3)
        self.assertIn("coverage_below_publish_threshold", got["reasons"])
        self.assertEqual(got["last_success_at"], "2026-12-09T07:30:01+08:00")

    def test_success_breaks_the_chain(self):
        self._run("r2", "success", "types=bond", "2026-12-10T12:44:19+08:00")
        self._run("r1", "failed", "publish_exception", "2026-12-09T21:30:02+08:00")
        got = ops_health._stall_block(self.conn, datetime.now(db.CN))
        self.assertEqual(got["status"], "ok")
        self.assertEqual(got["consecutive_windows"], 0)

    def test_skip_counted_as_non_success(self):
        self._run("r1", "skipped", "reason=no_effective_nav_date",
                  "2026-12-10T12:44:19+08:00")
        got = ops_health._stall_block(self.conn, datetime.now(db.CN), warn_windows=1)
        self.assertEqual(got["status"], "warn")
        self.assertEqual(got["reasons"], ["no_effective_nav_date"])


class LeaseReleaseTest(Base):
    """2026-12-10 生产事故：Lease 缺 release()，cmd_nav_fuse 的 finally 被
    except Exception 吞掉，融合跑完锁挂到 TTL，后续 daily 与融合全部 lock_held。
    这里钉住"显式释放必须真的释放、重复释放安全、释放后 __exit__ 不报错"。
    """

    def test_explicit_release_frees_lock(self):
        lease = lock_mod.Lease(self.conn, lock_mod.DAILY_LOCK, run_id="r1")
        lease.__enter__()
        self.assertIsNone(lock_mod.holder(self.conn, lock_mod.DAILY_LOCK)["released_at"])
        self.assertTrue(lease.release())
        row = lock_mod.holder(self.conn, lock_mod.DAILY_LOCK)
        self.assertIsNotNone(row["released_at"])
        # 释放后另一个租约可以正常拿到
        other = lock_mod.Lease(self.conn, lock_mod.DAILY_LOCK, run_id="r2")
        other.__enter__()
        self.assertEqual(other.owner, lock_mod.holder(self.conn, lock_mod.DAILY_LOCK)["owner"])
        other.release()

    def test_release_twice_returns_false(self):
        lease = lock_mod.Lease(self.conn, lock_mod.DAILY_LOCK, run_id="r1")
        lease.__enter__()
        self.assertTrue(lease.release())
        self.assertFalse(lease.release())

    def test_exit_after_release_is_safe(self):
        with lock_mod.Lease(self.conn, lock_mod.DAILY_LOCK, run_id="r1") as lease:
            self.assertTrue(lease.release())
        row = lock_mod.holder(self.conn, lock_mod.DAILY_LOCK)
        self.assertIsNotNone(row["released_at"])
        events = [r[0] for r in self.conn.execute(
            "SELECT action FROM daily_lock_event WHERE lock_name=? ORDER BY rowid",
            (lock_mod.DAILY_LOCK,)).fetchall()]
        self.assertEqual(events.count("released"), 1)


if __name__ == "__main__":
    unittest.main()
