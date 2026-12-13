"""Stage 6.17 前瞻修复回归：JOIN 扇出、重复 member、输入指纹与时间语义。"""
import sqlite3
import unittest
from datetime import date, timedelta

from fundana import db, forward


class ForwardFanoutTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        db.migrate(self.conn)
        self.today = date.fromisoformat(db.today_cn())
        self.biz = (self.today - timedelta(days=60)).isoformat()
        self.conn.execute(
            "INSERT INTO forward_cohort(cohort_id, run_id, publication_id, business_date,"
            " source, universe_count, investable_count, created_at) VALUES(?,?,?,?,?,?,?,?)",
            ("c1", "r1", "p1", self.biz, "live", 10, 5, db.now_iso()))
        # 同一 (cohort,fcode) 3 行：formal + control_risk + 另一条 formal（matched_to 不同）
        for role, matched in (("formal", "000001"), ("control_risk", "000009"),
                              ("formal", "000008")):
            self.conn.execute(
                "INSERT INTO forward_member(cohort_id, fcode, role, matched_to)"
                " VALUES(?,?,?,?)", ("c1", "000001", role, matched))
        start = date.fromisoformat(self.biz)
        for i in range(1, 61):
            d = (start + timedelta(days=i)).isoformat()
            self.conn.execute(
                "INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, acc_nav, nav_source)"
                " VALUES(?,?,?,?,?)",
                ("000001", d, 1.0 + i / 1000.0, 1.0 + i / 1000.0, "test"))
        self.conn.commit()

    def test_evaluate_counts_each_observation_once(self):
        out = forward.evaluate(self.conn, {"forward": {"horizons_days": [30]}}, cohort_id="c1",
                               today=self.today.isoformat())
        self.assertEqual(out["matured"] + out["not_ready"] + out["unverifiable"], 1,
                         "同一 (cohort,fcode,horizon) 只能算一次观察")
        n = self.conn.execute("SELECT COUNT(*) FROM forward_observation").fetchone()[0]
        self.assertEqual(n, 1)

    def test_summary_does_not_fan_out(self):
        forward.evaluate(self.conn, {"forward": {"horizons_days": [30]}}, cohort_id="c1",
                         today=self.today.isoformat())
        out = forward.summary(self.conn)
        row = out["rows"][0]
        self.assertEqual(sum(row["status_counts"].values()), 1)
        self.assertEqual(row["formal"]["n"], 1)

    def test_input_hash_is_recorded_and_sensitive(self):
        forward.evaluate(self.conn, {"forward": {"horizons_days": [30]}}, cohort_id="c1",
                         today=self.today.isoformat())
        h1 = self.conn.execute("SELECT input_hash FROM forward_observation").fetchone()[0]
        self.assertTrue(h1 and len(h1) == 64)
        # 改一条输入净值 → 指纹必须变
        self.conn.execute("UPDATE fund_nav_daily SET unit_nav = unit_nav + 0.01"
                          " WHERE nav_date = ?", ((date.fromisoformat(self.biz)
                                                   + timedelta(days=10)).isoformat(),))
        self.conn.commit()
        forward.evaluate(self.conn, {"forward": {"horizons_days": [30]}}, cohort_id="c1",
                         today=self.today.isoformat())
        h2 = self.conn.execute("SELECT input_hash FROM forward_observation").fetchone()[0]
        self.assertNotEqual(h1, h2)

    def test_last_value_changed_at_only_moves_when_value_changes(self):
        forward.evaluate(self.conn, {"forward": {"horizons_days": [30]}}, cohort_id="c1",
                         today=self.today.isoformat())
        row = self.conn.execute(
            "SELECT computed_at, last_attempted_at, last_value_changed_at"
            " FROM forward_observation").fetchone()
        self.assertEqual(row["last_value_changed_at"], row["computed_at"])
        first = row["last_value_changed_at"]
        forward.evaluate(self.conn, {"forward": {"horizons_days": [30]}}, cohort_id="c1",
                         today=self.today.isoformat())
        row2 = self.conn.execute(
            "SELECT computed_at, last_attempted_at, last_value_changed_at"
            " FROM forward_observation").fetchone()
        # 同输入重算：值没变 → 值变更时刻不动，尝试时刻刷新
        self.assertEqual(row2["last_value_changed_at"], first)


if __name__ == "__main__":
    unittest.main()
