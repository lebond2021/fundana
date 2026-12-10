"""F-30 发布签名判定测试（两层判定里的第二层）。"""
from __future__ import annotations

import json
import os
import tempfile
import unittest

from fundana.publish import signature as sig_mod


class FakeCfg:
    def __init__(self, root):
        self.root = root
        self.config_hash = "hash-a"
        self.code_version = "0.1.0"


class FakeConn:
    """只回答 screen_board_member 查询，避免引入整库。"""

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
    """模拟生产库：没有 screen_board_member，成员在 screen_pick。"""

    def __init__(self, members):
        self.members = members
        self.queries = []

    def execute(self, sql, args):
        self.queries.append(sql)
        if "screen_board_member" in sql:
            import sqlite3
            raise sqlite3.OperationalError("no such table: screen_board_member")
        rows = []
        if "screen_pick" in sql:
            run_id, board = args
            rows = [(c,) for c in self.members.get((run_id, board), [])]
        return type("Cur", (), {"fetchall": staticmethod(lambda: rows),
                                "fetchone": staticmethod(lambda: None)})()


class SignatureInputsTest(unittest.TestCase):
    """§五：只看榜单成员不够——净值被修订、指标/池变化都必须算实质变化。

    反过来，指标"重算时刻"变了但内容没变，不能触发发布。
    """

    def setUp(self):
        import sqlite3
        self.tmp = tempfile.mkdtemp(prefix="sig-in-")
        self.cfg = FakeCfg(self.tmp)
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
            CREATE TABLE fund_nav_daily(fcode TEXT, nav_date TEXT, unit_nav REAL);
            CREATE TABLE run_context_v2(context_id TEXT, business_date TEXT, universe_hash TEXT,
                                        universe_size INTEGER, covered_on_as_of INTEGER,
                                        created_at TEXT);
            CREATE TABLE fund_metric(fcode TEXT, end_date TEXT, computed_at TEXT);
            CREATE TABLE screen_run(run_id TEXT PRIMARY KEY, batch_id TEXT);
            CREATE TABLE screen_threshold(batch_id TEXT, scope TEXT, metric TEXT, created_at TEXT);
            CREATE TABLE screen_pick(run_id TEXT, board TEXT, rank INTEGER, fcode TEXT);
        """)
        self.conn.execute("INSERT INTO fund_nav_daily VALUES ('000003','2026-12-08',0.916)")
        self.conn.execute("INSERT INTO run_context_v2 VALUES"
                          " ('ctx1','2026-12-08','h1',2,2,'2026-12-09T07:30:00+08:00')")
        self.conn.execute("INSERT INTO fund_metric VALUES ('000003','2026-09-30','t1')")
        self.conn.execute("INSERT INTO screen_run VALUES ('r1','daily-2026-12-08-v11')")
        self.conn.execute("INSERT INTO screen_threshold VALUES"
                          " ('daily-2026-12-08-v11','global','composite_floor','t1')")
        self.conn.execute("INSERT INTO screen_pick VALUES ('r1','bond_stable',1,'000003')")
        self.conn.commit()

    def _compute(self):
        return sig_mod.compute(self.conn, as_of="2026-12-08", nav_as_of="2026-12-08",
                               metric_as_of="2026-12-08", screen_run="r1",
                               config_hash="hash-a", code_version="0.1.0",
                               boards=("bond_stable",), business_date="2026-12-08")

    def test_inputs_are_recorded(self):
        out = self._compute()["parts"]["inputs"]
        self.assertEqual(out["nav"]["rows"], 1)
        self.assertNotIn("context_id", out["universe"])
        self.assertEqual(out["thresholds"]["batch_id"], "daily-2026-12-08-v11")

    def test_nav_revision_changes_signature(self):
        a = self._compute()
        self.conn.execute("UPDATE fund_nav_daily SET unit_nav=0.917 WHERE fcode='000003'")
        self.conn.commit()
        b = self._compute()
        self.assertNotEqual(a["signature"], b["signature"])
        d = sig_mod.diff(a, b)
        self.assertIn("inputs", d["changed"])

    def test_metric_recompute_alone_is_not_material(self):
        a = self._compute()
        self.conn.execute("UPDATE fund_metric SET computed_at='t2'")
        self.conn.commit()
        b = self._compute()
        self.assertEqual(a["signature"], b["signature"])

    def test_context_id_change_alone_is_not_material(self):
        a = self._compute()
        self.conn.execute("INSERT INTO run_context_v2 VALUES"
                          " ('ctx2','2026-12-08','h1',2,2,'2026-12-09T09:30:00+08:00')")
        self.conn.commit()
        b = self._compute()
        self.assertEqual(a["signature"], b["signature"])
        self.assertEqual(a["parts"]["inputs"], b["parts"]["inputs"])

    def test_universe_change_is_material(self):
        a = self._compute()
        self.conn.execute("UPDATE run_context_v2 SET universe_hash='h2'")
        self.conn.commit()
        b = self._compute()
        self.assertIn("inputs", sig_mod.diff(a, b)["changed"])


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
        """生产库没有 screen_board_member：必须回退 screen_pick，不能整轮报错。

        隔离集成实测：signature.compute 恒抛 no such table → F-30 第二层失效，
        同日第二轮照发 generation 96。
        """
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
        sig_mod.save(self.cfg, generation=96, signature=s, run_id="r1")
        skip, info = sig_mod.should_skip(self.cfg, s)
        self.assertTrue(skip)
        self.assertEqual(info["reason"], "no_material_change")
        self.assertEqual(info["previous_generation"], 96)

    def test_force_never_skips(self):
        s = self._compute()
        sig_mod.save(self.cfg, generation=96, signature=s)
        skip, info = sig_mod.should_skip(self.cfg, s, force=True)
        self.assertFalse(skip)
        self.assertEqual(info["reason"], "force")

    def test_material_change_reports_detail(self):
        sig_mod.save(self.cfg, generation=96, signature=self._compute())
        conn2 = FakeConn({("r1", "bond_stable"): ["000003"], ("r1", "bond_core"): ["000010"]})
        new = self._compute(conn=conn2)
        skip, info = sig_mod.should_skip(self.cfg, new)
        self.assertFalse(skip)
        self.assertEqual(info["reason"], "material_change")
        self.assertIn("board:bond_stable", info["changed"])
        self.assertEqual(info["detail"]["board:bond_stable"]["removed"], ["000005"])

    def test_nav_date_change_is_material(self):
        sig_mod.save(self.cfg, generation=96, signature=self._compute())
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
