"""F-30 第二层判定 + F-69 同日重复发布（Stage 6.11 / D-71）。

判定的目标不是"有没有变化"，而是"发布内容有没有变化"：
采集漂移（覆盖率、重算时刻、context_id）不算，净值/指标/阈值/可投资状态/榜单顺序算。
"""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import unittest

from fundana.publish import signature as sig_mod


class FakeCfg:
    def __init__(self, root):
        self.root = root
        self.config_hash = "hash-a"
        self.code_version = "0.1.0"


class FakeConn:
    """只回答榜单成员查询，避免引入整库。"""

    def __init__(self, members):
        self.members = members          # {(run, board): [codes]}

    def execute(self, sql, args):
        rows = []
        if "screen_board_member" in sql or "screen_pick" in sql:
            run_id, board = args
            rows = [(c,) for c in self.members.get((run_id, board), [])]
        return type("Cur", (), {"fetchall": staticmethod(lambda: rows),
                                "fetchone": staticmethod(lambda: None)})()


class PickFallbackConn:
    """模拟生产库：没有 screen_board_member，成员在 screen_pick（带名次）。"""

    def __init__(self, members):
        self.members = members
        self.queries = []

    def execute(self, sql, args):
        self.queries.append(sql)
        if "screen_board_member" in sql:
            raise sqlite3.OperationalError("no such table: screen_board_member")
        rows = []
        if "screen_pick" in sql:
            run_id, board = args
            rows = [(c,) for c in self.members.get((run_id, board), [])]
        return type("Cur", (), {"fetchall": staticmethod(lambda: rows),
                                "fetchone": staticmethod(lambda: None)})()


DDL = """
CREATE TABLE fund_nav_daily(fcode TEXT, nav_date TEXT, unit_nav REAL);
CREATE TABLE run_context_v2(context_id TEXT, business_date TEXT, universe_hash TEXT,
                            universe_size INTEGER, covered_on_as_of INTEGER,
                            created_at TEXT);
CREATE TABLE fund_metric(fcode TEXT, period_days INTEGER, formula_contract TEXT,
                         total_return_pct REAL, annual_dec REAL, vol_dec REAL,
                         mdd_dec REAL, sharpe REAL, sortino REAL, calmar_dec REAL,
                         end_date TEXT, computed_at TEXT);
CREATE TABLE screen_run(run_id TEXT PRIMARY KEY, batch_id TEXT,
                        screen_contract TEXT, formula_contract TEXT);
CREATE TABLE screen_threshold(batch_id TEXT, scope TEXT, metric TEXT,
                              enter_value REAL, exit_value REAL, n INTEGER,
                              quantile REAL, created_at TEXT);
CREATE TABLE screen_pick(run_id TEXT, board TEXT, rank INTEGER, fcode TEXT);
CREATE TABLE fund_buyable_daily(fcode TEXT, business_date TEXT, buyable_state TEXT);
"""


class SignatureInputsTest(unittest.TestCase):
    """§五：只看榜单成员不够——净值被修订、指标/池变化都必须算实质变化；
    反过来，覆盖率与重算时刻变了但内容没变，不能触发发布（F-69）。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="sig-in-")
        self.cfg = FakeCfg(self.tmp)
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(DDL)
        self.conn.execute("INSERT INTO fund_nav_daily VALUES ('000003','2026-12-08',0.916)")
        self.conn.execute("INSERT INTO run_context_v2 VALUES"
                          " ('ctx1','2026-12-08','h1',2,2,'2026-12-09T07:30:00+08:00')")
        self.conn.execute(
            "INSERT INTO fund_metric VALUES ('000003',365,'fundana-risk-2026.12.1',"
            "3.1,3.0,0.8,-1.2,1.7,2.4,2.1,'2026-12-08','t1')")
        self.conn.execute("INSERT INTO screen_run VALUES"
                          " ('r1','daily-2026-12-08-v11','fundana-screen-2026.11.9',"
                          "'fundana-risk-2026.12.1')")
        self.conn.execute("INSERT INTO screen_threshold VALUES"
                          " ('daily-2026-12-08-v11','global','composite_floor',62.0,58.0,2199,0.7,'t1')")
        self.conn.execute("INSERT INTO screen_pick VALUES ('r1','bond_stable',1,'000003')")
        self.conn.execute("INSERT INTO fund_buyable_daily VALUES"
                          " ('000003','2026-12-08','buyable_confirmed_yes')")
        self.conn.commit()

    def _compute(self, **kw):
        base = dict(as_of="2026-12-08", nav_as_of="2026-12-08", metric_as_of="2026-12-08",
                    screen_run="r1", config_hash="hash-a", code_version="0.1.0",
                    boards=("bond_stable",), business_date="2026-12-08")
        base.update(kw)
        return sig_mod.compute(self.conn, **base)

    def test_inputs_are_recorded(self):
        out = self._compute()["parts"]["inputs"]
        self.assertEqual(out["nav"]["rows"], 1)
        self.assertNotIn("context_id", out["universe"])
        self.assertEqual(out["thresholds"]["batch_id"], "daily-2026-12-08-v11")
        self.assertEqual(out["metric"]["rows"], 1)
        self.assertEqual(out["investability"]["date"], "2026-12-08")
        self.assertEqual(out["contracts"]["screen"], "fundana-screen-2026.11.9")

    def test_nav_revision_changes_signature(self):
        a = self._compute()
        self.conn.execute("UPDATE fund_nav_daily SET unit_nav=0.917 WHERE fcode='000003'")
        self.conn.commit()
        b = self._compute()
        self.assertNotEqual(a["signature"], b["signature"])
        self.assertIn("input:nav", sig_mod.diff(a, b)["changed"])
        self.assertEqual(sig_mod.revision_reason(sig_mod.diff(a, b)["changed"]),
                         "nav_revision")

    def test_metric_recompute_alone_is_not_material(self):
        a = self._compute()
        self.conn.execute("UPDATE fund_metric SET computed_at='t2'")
        self.conn.commit()
        self.assertEqual(a["signature"], self._compute()["signature"])

    def test_metric_value_change_is_material(self):
        a = self._compute()
        self.conn.execute("UPDATE fund_metric SET sortino=9.9")
        self.conn.commit()
        b = self._compute()
        self.assertIn("input:metric", sig_mod.diff(a, b)["changed"])
        self.assertEqual(sig_mod.revision_reason(sig_mod.diff(a, b)["changed"]),
                         "metric_revision")

    def test_threshold_created_at_is_not_material(self):
        """created_at 每轮都变；把它算进签名会让同日重跑永远"有变化"（F-69 根因之一）。"""
        a = self._compute()
        self.conn.execute("UPDATE screen_threshold SET created_at='t9'")
        self.conn.commit()
        self.assertEqual(a["signature"], self._compute()["signature"])

    def test_threshold_value_change_is_material(self):
        a = self._compute()
        self.conn.execute("UPDATE screen_threshold SET enter_value=63.0")
        self.conn.commit()
        b = self._compute()
        self.assertIn("input:thresholds", sig_mod.diff(a, b)["changed"])

    def test_coverage_drift_is_not_material(self):
        """覆盖率变化不是发布内容：07:30 与 12:44 两轮采集差异不得再发一代（F-69）。"""
        a = self._compute()
        self.conn.execute("UPDATE run_context_v2 SET covered_on_as_of=1")
        self.conn.commit()
        self.assertEqual(a["signature"], self._compute()["signature"])

    def test_context_id_change_alone_is_not_material(self):
        a = self._compute()
        self.conn.execute("INSERT INTO run_context_v2 VALUES"
                          " ('ctx2','2026-12-08','h1',2,2,'2026-12-09T09:30:00+08:00')")
        self.conn.commit()
        self.assertEqual(a["signature"], self._compute()["signature"])

    def test_universe_change_is_material(self):
        a = self._compute()
        self.conn.execute("UPDATE run_context_v2 SET universe_hash='h2'")
        self.conn.commit()
        b = self._compute()
        self.assertIn("input:universe", sig_mod.diff(a, b)["changed"])

    def test_investability_change_is_material(self):
        a = self._compute()
        self.conn.execute("UPDATE fund_buyable_daily SET buyable_state='buyable_confirmed_no'")
        self.conn.commit()
        b = self._compute()
        self.assertIn("input:investability", sig_mod.diff(a, b)["changed"])
        self.assertEqual(sig_mod.revision_reason(sig_mod.diff(a, b)["changed"]),
                         "investability_change")

    def test_policy_change_is_material(self):
        a = self._compute(policy={"coverage_mode": "active_pilot", "quota_mode": "coupled"})
        b = self._compute(policy={"coverage_mode": "active_pilot", "quota_mode": "independent"})
        self.assertNotEqual(a["signature"], b["signature"])
        self.assertIn("policy", sig_mod.diff(a, b)["changed"])
        self.assertEqual(sig_mod.revision_reason(sig_mod.diff(a, b)["changed"]),
                         "policy_change")

    def test_board_rank_order_is_material(self):
        """名次是业务内容：成员相同但顺序变了，榜单就不是同一份。"""
        self.conn.execute("INSERT INTO screen_pick VALUES ('r1','bond_stable',2,'000005')")
        self.conn.commit()
        a = self._compute()
        self.conn.execute("UPDATE screen_pick SET rank=1 WHERE fcode='000005'")
        self.conn.execute("UPDATE screen_pick SET rank=2 WHERE fcode='000003'")
        self.conn.commit()
        b = self._compute()
        d = sig_mod.diff(a, b)
        self.assertIn("board:bond_stable", d["changed"])
        self.assertEqual(d["detail"]["board:bond_stable"]["added"], [])
        self.assertTrue(d["detail"]["board:bond_stable"]["order_changed"])


class SignatureTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="sig-")
        self.cfg = FakeCfg(self.tmp)
        self.conn = FakeConn({("r1", "bond_stable"): ["000003", "000005"],
                              ("r1", "bond_core"): ["000010"]})

    def _compute(self, conn=None, **kw):
        base = dict(as_of="2026-12-08", nav_as_of="2026-12-08", metric_as_of="2026-12-08",
                    screen_run="r1", config_hash="hash-a", code_version="0.1.0",
                    boards=("bond_stable", "bond_core"))
        base.update(kw)
        return sig_mod.compute(conn or self.conn, **base)

    def test_same_inputs_same_signature(self):
        a = self._compute()
        b = self._compute()
        self.assertEqual(a["signature"], b["signature"])
        self.assertEqual(a["board_sizes"], {"bond_stable": 2, "bond_core": 1})

    def test_board_member_change_changes_signature(self):
        a = self._compute()
        conn2 = FakeConn({("r1", "bond_stable"): ["000003"], ("r1", "bond_core"): ["000010"]})
        b = self._compute(conn=conn2)
        self.assertNotEqual(a["signature"], b["signature"])

    def test_board_members_fall_back_to_screen_pick(self):
        """生产库没有 screen_board_member：必须回退 screen_pick，不能整轮报错。"""
        conn = PickFallbackConn({("r1", "bond_stable"): ["000003", "000005"],
                                 ("r1", "bond_core"): ["000010"]})
        out = self._compute(conn=conn)
        self.assertEqual(out["board_sizes"], {"bond_stable": 2, "bond_core": 1})
        self.assertTrue(any("screen_pick" in q for q in conn.queries))

    def test_first_run_never_skips(self):
        skip, info = sig_mod.should_skip(self.cfg, self._compute())
        self.assertFalse(skip)
        self.assertEqual(info["reason"], "no_previous_signature")

    def test_identical_signature_skips(self):
        s = self._compute()
        sig_mod.save(self.cfg, generation=99, signature=s, run_id="r1")
        skip, info = sig_mod.should_skip(self.cfg, s)
        self.assertTrue(skip)
        self.assertEqual(info["reason"], "no_material_change")
        self.assertEqual(info["previous_generation"], 99)

    def test_force_never_skips(self):
        s = self._compute()
        sig_mod.save(self.cfg, generation=99, signature=s)
        skip, info = sig_mod.should_skip(self.cfg, s, force=True)
        self.assertFalse(skip)
        self.assertEqual(info["reason"], "force")

    def test_material_change_reports_detail(self):
        sig_mod.save(self.cfg, generation=99, signature=self._compute())
        conn2 = FakeConn({("r1", "bond_stable"): ["000003"], ("r1", "bond_core"): ["000010"]})
        new = self._compute(conn=conn2)
        skip, info = sig_mod.should_skip(self.cfg, new)
        self.assertFalse(skip)
        self.assertEqual(info["reason"], "material_change")
        self.assertIn("board:bond_stable", info["changed"])
        self.assertEqual(info["detail"]["board:bond_stable"]["removed"], ["000005"])

    def test_nav_date_change_is_material(self):
        sig_mod.save(self.cfg, generation=99, signature=self._compute())
        skip, info = sig_mod.should_skip(self.cfg, self._compute(as_of="2026-12-09",
                                                                nav_as_of="2026-12-09",
                                                                metric_as_of="2026-12-09"))
        self.assertFalse(skip)
        self.assertIn("nav_as_of", info["changed"])

    def test_state_file_is_json_and_atomic(self):
        s = self._compute()
        path = sig_mod.save(self.cfg, generation=97, signature=s, run_id="r1")
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual(data["generation"], 97)
        self.assertFalse(os.path.exists(path + ".tmp"))


if __name__ == "__main__":
    unittest.main()
