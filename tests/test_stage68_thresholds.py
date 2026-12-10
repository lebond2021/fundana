"""F-48：阈值证据可复现。

缺陷原形（生产 20261209T073753-screen-a6bbca 的 dynamic_binding.json）：
composite_q70_raw=null / composite_floor=null / dynamic_inactive=false /
threshold_availability.metadata_present=["n"]。估计函数算得出 q70，
但 freeze 只写 7 条必要阈值，同批次重跑 load_frozen 读回元数据全空。
"""
import sqlite3
import unittest

from fundana.screen import engine as E
from fundana.screen import thresholds as T


def _cand(code: str, style: str, *, composite_annual: float, fee: float = 0.4) -> E.Candidate:
    return E.Candidate({
        "fcode": code, "style_code": style, "cost_1y_pct": fee,
        "asset_scale_billion": 10.0,
        "metrics": {
            365: {"annual_dec": composite_annual, "sharpe": 1.0, "sortino": 1.4,
                  "calmar_dec": 2.0, "non_negative_ratio_pct": 60.0,
                  "positive_ratio_pct": 55.0},
            1095: {"annual_dec": composite_annual, "sharpe": 1.0, "sortino": 1.4,
                   "calmar_dec": 2.0, "non_negative_ratio_pct": 60.0},
        },
    })


def _conn(with_meta: bool = True) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE screen_batch(batch_id TEXT PRIMARY KEY, profile TEXT,"
        " anchor_business_date TEXT, config_hash TEXT, formula_contract TEXT,"
        " screen_contract TEXT, frozen_at TEXT, status TEXT, note TEXT,"
        " baseline_run_id TEXT)")
    conn.execute(
        "CREATE TABLE screen_threshold(batch_id TEXT, scope TEXT, metric TEXT,"
        " enter_value REAL, exit_value REAL, n INTEGER, quantile REAL,"
        " created_at TEXT)")
    if with_meta:
        conn.execute(
            "CREATE TABLE screen_threshold_meta(batch_id TEXT, scope TEXT, key TEXT,"
            " value_json TEXT, created_at TEXT,"
            " PRIMARY KEY(batch_id, scope, key))")
    return conn


class DynamicEvidenceTest(unittest.TestCase):
    def test_estimate_exposes_raw_quantiles_and_params(self):
        cands = [_cand("00000%d" % i, "bond_pure", composite_annual=70 + i) for i in range(20)]
        scores = {c["fcode"]: {"composite": 60.0 + i} for i, c in enumerate(cands)}
        dyn = E.dynamic_thresholds(cands, scores)
        g = dyn["global"]
        self.assertEqual(g["mother_n"], 20)
        self.assertEqual(g["winsor"], [0.05, 0.95])
        self.assertIsNotNone(g["composite_q70_raw"])
        self.assertEqual(g["composite_floor"], T.FIXED["composite_min"])
        self.assertEqual(g["dynamic_inactive"],
                         g["composite_q70_raw"] < T.FIXED["composite_min"])
        self.assertIn("annual_1y", g["quantile_raw"])
        self.assertEqual(dyn["params"]["mother_n"], 20)
        self.assertEqual(dyn["params"]["winsor"], [0.05, 0.95])

    def test_small_style_falls_back_without_fake_thresholds(self):
        cands = [_cand("0000%02d" % i, "bond_pure", composite_annual=70) for i in range(5)]
        scores = {c["fcode"]: {"composite": 70.0} for c in cands}
        dyn = E.dynamic_thresholds(cands, scores)
        self.assertEqual(dyn["by_style"]["bond_pure"], {"n": 5, "fallback": "global"})


class FreezeEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.conn = _conn()
        cands = [_cand("0000%02d" % i, "bond_pure", composite_annual=60 + i) for i in range(30)]
        self.scores = {c["fcode"]: {"composite": 55.0 + i} for i, c in enumerate(cands)}
        self.dyn = E.dynamic_thresholds(cands, self.scores)

    def test_freeze_writes_meta_and_load_restores_it(self):
        n = E.freeze_thresholds(self.conn, "b1", self.dyn, "2026-12-08")
        self.assertGreater(n, 0)
        rows = self.conn.execute(
            "SELECT key FROM screen_threshold_meta WHERE batch_id='b1' AND scope='global'"
        ).fetchall()
        keys = {r["key"] for r in rows}
        self.assertTrue({"composite_q70_raw", "composite_floor", "style_floor",
                         "winsor", "quantile_raw", "params", "mother_n"} <= keys)
        frozen = E.load_frozen(self.conn, "b1")
        # 关键断言：不再把"没记录"渲染成 null / false
        self.assertEqual(frozen["global"]["composite_q70_raw"],
                         self.dyn["global"]["composite_q70_raw"])
        self.assertEqual(frozen["global"]["dynamic_inactive"],
                         self.dyn["global"]["dynamic_inactive"])
        self.assertEqual(frozen["global"]["style_floor"], self.dyn["global"]["style_floor"])
        avail = E.threshold_availability(frozen)
        self.assertTrue(avail["usable"])
        self.assertTrue({"n", "composite_q70_raw", "composite_floor",
                         "dynamic_inactive", "style_floor"}
                        <= set(avail["metadata_present"]))

    def test_threshold_evidence_reports_scope_values(self):
        E.freeze_thresholds(self.conn, "b2", self.dyn, "2026-12-08")
        ev = E.threshold_evidence(self.conn, "b2")
        self.assertTrue(ev["available"])
        self.assertIn("global", ev["scopes"])
        self.assertIn("bond_pure", ev["scopes"])
        self.assertEqual(ev["scopes"]["bond_pure"]["n"], 30)
        self.assertIsNotNone(ev["scopes"]["global"]["composite_min"])
        self.assertTrue(ev["availability"]["usable"])
        self.assertEqual(ev["params"]["mother_n"] or ev["scopes"]["global"]["mother_n"], 30)

    def test_old_database_without_meta_table_still_freezes(self):
        conn = _conn(with_meta=False)
        E.freeze_thresholds(conn, "b3", self.dyn, "2026-12-08")
        frozen = E.load_frozen(conn, "b3")
        self.assertTrue(frozen["frozen"])
        self.assertIsNotNone(frozen["global"]["composite_min"])
        # 迁移前的老库：元数据未知，保持 None，不伪造 false
        self.assertIsNone(frozen["global"].get("composite_q70_raw"))

    def test_missing_batch_returns_not_available(self):
        ev = E.threshold_evidence(self.conn, "nope")
        self.assertFalse(ev["available"])
        self.assertEqual(ev["scopes"], {})


if __name__ == "__main__":
    unittest.main()
