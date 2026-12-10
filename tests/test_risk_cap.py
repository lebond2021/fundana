"""P1-3：风险维度降级为上限（risk_as_cap_only）的权重与评分行为。"""
import unittest

from fundana.screen import engine, thresholds as T


class RiskCappedWeightsTest(unittest.TestCase):
    def test_sum_is_preserved(self):
        for w in (T.SHORT_CORE_WEIGHTS, T.LONG_CORE_WEIGHTS,
                  T.SHORT_FORMAL_WEIGHTS, T.LONG_FORMAL_WEIGHTS):
            capped = T.risk_capped(w)
            self.assertAlmostEqual(sum(capped.values()), sum(w.values()), places=4)
            self.assertEqual(set(capped), set(w))

    def test_risk_keys_are_capped(self):
        capped = T.risk_capped(T.LONG_CORE_WEIGHTS)
        for k in T.RISK_KEYS:
            if k in capped:
                self.assertLessEqual(capped[k], T.RISK_CAP_WEIGHT_CAP + 1e-9, k)

    def test_no_risk_key_returns_copy(self):
        w = {"composite": 0.85, "return_6m": 0.15}
        self.assertEqual(T.risk_capped(w), w)
        self.assertEqual(T.risk_capped({}), {})

    def test_only_risk_keys_returns_copy(self):
        w = {"mdd": 0.5, "vol": 0.5}
        self.assertEqual(T.risk_capped(w), w)


class ScoreCandidateRiskCapTest(unittest.TestCase):
    PCTS = {
        "return_1m": 50.0, "return_3m": 50.0, "sharpe": 50.0, "sortino": 50.0,
        "vol": 0.0, "mdd": 0.0, "calmar": 0.0,
        "annual": 50.0, "annual_3y": 50.0, "return_6m": 50.0, "return_1y": 50.0,
        "mdd_3y": 0.0, "vol_3y": 0.0, "calmar_3y": 0.0, "mdd_5y": 0.0,
    }

    def _cand(self):
        return {"fcode": "000001", "metric_comparable": True, "metrics": {},
                "coverage_ratio_3y": 1.0, "coverage_ratio_5y": 1.0,
                "has_3y_annual": True, "has_5y_annual": True}

    def test_risk_cap_shrinks_risk_penalty(self):
        off = engine.score_candidate(self._cand(), dict(self.PCTS), None, False)
        on = engine.score_candidate(self._cand(), dict(self.PCTS), None, True)
        # 风险分位全 0：降权后综合分应更高（风险维度不再主导），但仍是同一量纲。
        self.assertGreater(on["composite"], off["composite"])
        self.assertGreater(on["formal_score"], off["formal_score"])
        self.assertLessEqual(on["composite"], 100.0)

    def _all_keys(self):
        keys = set(self.PCTS)
        for w in (T.SHORT_CORE_WEIGHTS, T.LONG_CORE_WEIGHTS,
                  T.SHORT_FORMAL_WEIGHTS, T.LONG_FORMAL_WEIGHTS, T.RANK_WEIGHTS):
            keys.update(w)
        return keys

    def test_risk_cap_keeps_perfect_score_ceiling(self):
        perfect = {k: 100.0 for k in self._all_keys()}
        on = engine.score_candidate(self._cand(), dict(perfect), None, True)
        off = engine.score_candidate(self._cand(), dict(perfect), None, False)
        self.assertAlmostEqual(on["composite"], off["composite"], places=2)
        self.assertAlmostEqual(on["formal_score"], off["formal_score"], places=2)


class RunScreenWiringTest(unittest.TestCase):
    def test_run_screen_reads_flag(self):
        import inspect
        src = inspect.getsource(engine.run_screen)
        self.assertIn('risk_cap = bool(rank_cfg.get("risk_as_cap_only", False))', src)
        # 两处评分调用点都必须把 risk_cap 传下去，否则开关只改一半。
        self.assertEqual(src.count("rank_weights, risk_cap)"), 2)


if __name__ == "__main__":
    unittest.main()
