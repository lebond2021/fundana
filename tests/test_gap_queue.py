"""Stage 6.1 §四/§五：披露日历状态 + 缺口队列分类配额（回归）。

对应生产事实（audit/2026-12-api-audit/stage6/disclosure_shadow_result.json）：
2,096 条未解决缺口里 due 765 / not_due 386 / not_expected 945，即过去 63%
的重试发给了"本来就不该有净值"的日期；同时 1,486 条 historical_gap 的
attempts 全为 0，被当天缺口的 500 配额挤死。
"""
from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from fundana import db, navcadence as nc, ops_health
from fundana.db import CN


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


def _weekdays(start: str, n: int) -> list[str]:
    out, cur = [], datetime.fromisoformat(start).date()
    while len(out) < n:
        if cur.weekday() < 5:
            out.append(cur.isoformat())
        cur += timedelta(days=1)
    return out


class GapBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = StubCfg(Path(self.tmp.name))
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _fund(self, code, **kw):
        cols = {"fcode": code, "name": code, "type_group": "bond",
                "identity_status": "ok", "fund_status": "active",
                "estab_date": "2015-01-01", "first_seen_date": "2020-01-01"}
        cols.update(kw)
        self.conn.execute("INSERT INTO fund(%s) VALUES(%s)"
                          % (",".join(cols), ",".join("?" * len(cols))),
                          tuple(cols.values()))

    def _navs(self, code, dates):
        for d in dates:
            self.conn.execute(
                "INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, acc_nav,"
                " growth_pct, nav_source) VALUES(?,?,?,?,?,?)",
                (code, d, 1.0, 1.0, 0.0, "em_b1"))
        self.conn.commit()

    def _gap(self, code, gap_date, reason="historical_gap", priority=20,
             first_seen=None, attempts=0):
        self.conn.execute(
            "INSERT INTO nav_gap_queue(fcode, gap_date, attempts, first_seen_at,"
            " reason, priority) VALUES(?,?,?,?,?,?)",
            (code, gap_date, attempts,
             first_seen or datetime.now(CN).isoformat(timespec="seconds"),
             reason, priority))
        self.conn.commit()


class RefreshStateTest(GapBase):
    def test_weekly_fund_non_disclosure_day_is_not_expected(self):
        self._fund("000111")
        fri = [d for d in _weekdays("2026-09-01", 70) if
               datetime.fromisoformat(d).weekday() == 4][:14]
        self._navs("000111", fri)
        self._gap("000111", "2026-12-03")          # 周四，周更基金不披露
        self._gap("000111", "2026-12-11")          # 未来日 → not_due
        res = ops_health.refresh_gap_states(self.conn, as_of="2026-12-08")
        rows = {r["gap_date"]: r for r in self.conn.execute(
            "SELECT gap_date, schedule_class, gap_state FROM nav_gap_queue")}
        self.assertEqual(rows["2026-12-03"]["schedule_class"], nc.WEEKLY)
        self.assertEqual(rows["2026-12-03"]["gap_state"], "not_expected")
        self.assertEqual(rows["2026-12-11"]["gap_state"], "not_due")
        self.assertEqual(res["checked"], 2)

    def test_daily_fund_weekday_gap_is_due(self):
        self._fund("000222")
        self._navs("000222", _weekdays("2026-06-01", 120))
        self._gap("000222", "2026-07-15")
        ops_health.refresh_gap_states(self.conn, as_of="2026-12-08")
        row = self.conn.execute(
            "SELECT schedule_class, gap_state FROM nav_gap_queue").fetchone()
        self.assertEqual(row["schedule_class"], nc.DAILY)
        self.assertEqual(row["gap_state"], "due")

    def test_liquidated_fund_gap_is_not_expected(self):
        self._fund("000333", fund_status="liquidated")
        self._navs("000333", _weekdays("2026-06-01", 60))
        self._gap("000333", "2026-07-15", reason="missing_on_as_of", priority=1)
        ops_health.refresh_gap_states(self.conn, as_of="2026-12-08")
        row = self.conn.execute("SELECT gap_state FROM nav_gap_queue").fetchone()
        self.assertEqual(row["gap_state"], "not_expected")

    def test_weekly_not_expected_carries_confirmed_evidence(self):
        """Stage 6.3 §十：周末/周更日历可证的 not_expected 记 confirmed + 下次复核日。"""
        self._fund("000555")
        fri = [d for d in _weekdays("2026-09-01", 70) if
               datetime.fromisoformat(d).weekday() == 4][:14]
        self._navs("000555", fri)
        self._gap("000555", "2026-12-03")
        ops_health.refresh_gap_states(self.conn, as_of="2026-12-08")
        row = self.conn.execute(
            "SELECT evidence_level, recheck_reason, next_check_at FROM nav_gap_queue"
        ).fetchone()
        self.assertEqual(row["evidence_level"], "confirmed")
        self.assertEqual(row["recheck_reason"], "weekly_cadence_weekday")
        self.assertTrue(row["next_check_at"])

    def test_unknown_schedule_is_bounded_not_permanent(self):
        """没有披露日历证据的基金不能永久排除，也不能高频——按固定周期复核。"""
        self._fund("000666")
        self._gap("000666", "2026-07-01")
        res = ops_health.refresh_gap_states(self.conn, as_of="2026-12-08")
        row = self.conn.execute(
            "SELECT gap_state, evidence_level, next_check_at FROM nav_gap_queue"
        ).fetchone()
        self.assertEqual(row["gap_state"], "due")
        self.assertIn(row["evidence_level"], ("confirmed", "unknown"))
        self.assertTrue(row["next_check_at"])
        self.assertEqual(res["by_evidence"].get("unknown", 0), 0 if row["evidence_level"] == "confirmed" else 1)

    def test_suspected_not_expected_rechecks_after_due_date(self):
        """suspected 到期后回到复核队列；confirmed 的 not_expected 仍不消费。"""
        self._fund("000777")
        self._navs("000777", _weekdays("2026-06-01", 120))
        self._gap("000777", "2026-07-06", reason="historical_gap", priority=20)
        self._gap("000778", "2026-07-07", reason="historical_gap", priority=20)
        for code, level, nxt in (("000777", "suspected", "2026-11-01"),
                                 ("000778", "confirmed", "2026-11-01")):
            self.conn.execute(
                "UPDATE nav_gap_queue SET gap_state='not_expected', evidence_level=?,"
                " next_check_at=?, recheck_reason='inferred_test' WHERE fcode=?",
                (level, nxt, code))
        self.conn.commit()
        plan = ops_health.plan_gaps(self.conn, 100)
        picked = {r["fcode"] for r in plan["picked"]}
        self.assertIn("000777", picked)
        self.assertNotIn("000778", picked)
        self.assertEqual(plan["skipped_states"].get("not_expected"), 1)

    def test_refresh_keeps_attempts_and_rows(self):
        self._fund("000444")
        self._navs("000444", _weekdays("2026-06-01", 120))
        self._gap("000444", "2026-07-15", attempts=3)
        ops_health.refresh_gap_states(self.conn, as_of="2026-12-08")
        row = self.conn.execute(
            "SELECT attempts, state_checked_at FROM nav_gap_queue").fetchone()
        self.assertEqual(row["attempts"], 3)
        self.assertTrue(row["state_checked_at"])
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM nav_gap_queue").fetchone()[0], 1)


class QuotaTest(GapBase):
    def test_historical_gap_not_starved_by_today_gaps(self):
        for i in range(300):
            self._gap("1%05d" % i, "2026-07-01", reason="missing_on_as_of", priority=1)
        for i in range(600):
            self._gap("2%05d" % i, "2026-06-01", reason="historical_gap", priority=20)
        plan = ops_health.plan_gaps(self.conn, 500)
        self.assertEqual(len(plan["picked"]), 500)
        self.assertGreaterEqual(plan["used"]["missing_on_as_of"], 250)
        self.assertGreaterEqual(plan["used"]["historical_gap"], 150)

    def test_aging_promotes_long_waiting_historical(self):
        old = (datetime.now(CN) - timedelta(days=90)).isoformat(timespec="seconds")
        self._gap("300001", "2026-06-01", reason="never_nav", priority=50)
        self._gap("300002", "2026-06-02", reason="never_nav", priority=50)
        self._gap("300003", "2026-06-03", first_seen=old)
        self._gap("300004", "2026-06-04", first_seen=old)
        plan = ops_health.plan_gaps(self.conn, 3)
        reasons = [r["reason"] for r in plan["picked"]]
        self.assertEqual(reasons.count("historical_gap"), 2)

    def test_skips_not_due_and_not_expected(self):
        self._fund("000555")
        self._navs("000555", _weekdays("2026-06-01", 120))
        ops_health.enqueue_gaps(self.conn, [("000555", "2026-07-15"),
                                            ("000555", "2026-12-20")],
                                reason="historical_gap", priority=20)
        self.conn.execute("UPDATE nav_gap_queue SET gap_state='not_expected'"
                          " WHERE gap_date='2026-07-15'")
        self.conn.execute("UPDATE nav_gap_queue SET gap_state='not_due'"
                          " WHERE gap_date='2026-12-20'")
        self.conn.commit()
        calls = []

        def fetch(code):
            calls.append(code)
            return {"ok": False}

        stats = ops_health.consume_gaps(self.conn, fetch, limit=50)
        self.assertEqual(calls, [])
        self.assertEqual(stats["attempted"], 0)
        self.assertEqual(stats["plan"]["skipped_states"],
                         {"not_due": 1, "not_expected": 1})

    def test_gap_stats_reports_by_state(self):
        self._fund("000666")
        self._navs("000666", _weekdays("2026-06-01", 120))
        ops_health.enqueue_gaps(self.conn, [("000666", "2026-07-15")],
                                reason="historical_gap", priority=20)
        ops_health.refresh_gap_states(self.conn, as_of="2026-12-08")
        stats = ops_health.gap_stats(self.conn)
        self.assertEqual(stats["by_state"], {"due": 1})
        self.assertEqual(stats["open"], 1)

    def test_gap_stats_due_now_uses_state_not_null_next_attempt(self):
        """due_now 不能把"next_attempt_at 为空"当成"现在到期"（Stage 6.4 §十一）。

        生产 2,096 条缺口 next_attempt_at 全 NULL，旧口径 due_now=2,096；
        真实该回补的是日历判出的 state='due'（765）。两个口径都要能读出来。
        """
        self._fund("000777")
        self._navs("000777", _weekdays("2026-06-01", 120))
        # 一条周末缺口（not_expected）＋ 一条工作日缺口（due），next_attempt_at 都不写
        ops_health.enqueue_gaps(self.conn, [("000777", "2026-12-05")],
                                reason="historical_gap", priority=20)
        ops_health.enqueue_gaps(self.conn, [("000777", "2026-12-07")],
                                reason="historical_gap", priority=20)
        ops_health.refresh_gap_states(self.conn, as_of="2026-12-08")
        stats = ops_health.gap_stats(self.conn)
        self.assertEqual(stats["open"], 2)
        self.assertEqual(stats["due_by_time"], 2)      # 老口径：NULL 即到期
        self.assertEqual(stats["due_by_state"], 1)     # 新口径：只有工作日那条
        self.assertEqual(stats["due_now"], 1)


if __name__ == "__main__":
    unittest.main()
