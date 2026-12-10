"""P1-1 配套：Deflated Sharpe Ratio 与逐队列统计。"""
from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

from fundana.audit import dsr as D
from fundana.audit import walkforward as wf


def _cyc(pattern, times):
    out = []
    for _ in range(times):
        out.extend(pattern)
    return out


class NormTest(unittest.TestCase):
    def test_ppf_matches_known_quantiles(self):
        for p, want in ((0.975, 1.959964), (0.025, -1.959964),
                        (0.001, -3.090232), (0.999, 3.090232),
                        (0.05, -1.644854), (0.95, 1.644854)):
            self.assertAlmostEqual(D._norm_ppf(p), want, places=5)
        self.assertAlmostEqual(D._norm_ppf(0.5), 0.0, places=9)

    def test_ppf_rejects_out_of_range(self):
        for p in (0.0, 1.0, -0.1, 1.5):
            with self.assertRaises(ValueError):
                D._norm_ppf(p)

    def test_cdf_roundtrip(self):
        for x in (-2.0, -0.5, 0.0, 1.96):
            self.assertAlmostEqual(D._norm_cdf(x), 0.5 * (1 + math.erf(x / math.sqrt(2))),
                                   places=12)


class ExpectedMaxSharpeTest(unittest.TestCase):
    def test_single_trial_has_no_deflation(self):
        self.assertEqual(D.expected_max_sharpe(1, 24), 0.0)

    def test_grows_with_trials(self):
        vals = [D.expected_max_sharpe(n, 24) for n in (2, 10, 100, 1000)]
        self.assertEqual(vals, sorted(vals))
        self.assertGreater(vals[-1], vals[0])

    def test_needs_enough_observations(self):
        self.assertEqual(D.expected_max_sharpe(10, 1), 0.0)
        # 观测越多，噪声能达到的最大 Sharpe 越小（sr 方差 ~ 1/(n-1)）
        self.assertLess(D.expected_max_sharpe(10, 100), D.expected_max_sharpe(10, 24))


class AutocorrTest(unittest.TestCase):
    def test_alternating_series_is_negative(self):
        xs = [1.0, -1.0] * 8
        self.assertLess(D.lag1_autocorr(xs), -0.5)
        # 负自相关不放大有效样本数（不奖励）
        self.assertEqual(D.effective_n(xs), float(len(xs)))

    def test_smooth_series_is_positive_and_shrinks_n(self):
        xs = [float(i) for i in range(12)]
        rho = D.lag1_autocorr(xs)
        self.assertGreater(rho, 0.5)
        self.assertLess(D.effective_n(xs), len(xs))
        self.assertGreaterEqual(D.effective_n(xs), 1.0)

    def test_short_series_has_no_estimate(self):
        self.assertIsNone(D.lag1_autocorr([1.0, 2.0]))
        self.assertIsNone(D.lag1_autocorr([1.0, 1.0, 1.0, 1.0]))


class DeflatedSharpeTest(unittest.TestCase):
    def test_strong_series_is_significant(self):
        xs = _cyc([0.0, 0.01, 0.02, 0.03, 0.04], 5)[:24]
        out = D.deflated_sharpe(xs, 1)
        self.assertTrue(out["ok"])
        self.assertGreaterEqual(out["dsr"], 0.95)
        self.assertEqual(out["verdict"], "significant")

    def test_noise_series_is_not_significant(self):
        xs = [0.01, -0.01] * 12
        out = D.deflated_sharpe(xs, 1)
        self.assertTrue(out["ok"])
        self.assertLess(out["dsr"], 0.95)
        self.assertEqual(out["verdict"], "not_significant")

    def test_more_trials_lower_the_probability(self):
        xs = _cyc([0.01, -0.005, 0.02, -0.01, 0.005, -0.002], 4)
        a = D.deflated_sharpe(xs, 1)["dsr"]
        b = D.deflated_sharpe(xs, 10)["dsr"]
        c = D.deflated_sharpe(xs, 100)["dsr"]
        self.assertGreater(a, b)
        self.assertGreater(b, c)

    def test_reports_effective_n_and_autocorr(self):
        xs = [float(i) for i in range(12)]
        out = D.deflated_sharpe(xs, 3)
        self.assertTrue(out["ok"])
        self.assertLess(out["effective_n"], out["n"])
        self.assertIsNotNone(out["lag1_autocorr"])
        self.assertEqual(out["n_trials"], 3)

    def test_degenerate_inputs_are_reported_not_faked(self):
        self.assertEqual(D.deflated_sharpe([0.1, 0.2], 5)["reason"], "too_few_obs")
        self.assertEqual(D.deflated_sharpe([0.3] * 8, 5)["reason"], "zero_variance")

    def test_none_values_are_dropped(self):
        out = D.deflated_sharpe([0.01, None, 0.02, None, 0.015, 0.03], 1)
        self.assertEqual(out["n"], 4)

    def test_p_value_of_sr(self):
        self.assertAlmostEqual(D.p_value_of_sr(0.0, 24), 0.5, places=6)
        self.assertLess(D.p_value_of_sr(2.0, 24), 0.05)
        self.assertIsNone(D.p_value_of_sr(1.0, 1))


class SeriesStatsTest(unittest.TestCase):
    def test_basic_shape(self):
        xs = [0.05, 0.07, 0.03, 0.06, 0.04, 0.08, 0.02, 0.05]
        out = wf.series_stats(xs, 1)
        self.assertEqual(out["n"], 8)
        self.assertAlmostEqual(out["mean"], 0.05, places=4)
        self.assertGreater(out["t"], 0)
        self.assertEqual(out["positive_ratio"], 1.0)
        lo, hi = out["ci95"]
        self.assertLess(lo, out["mean"])
        self.assertGreater(hi, out["mean"])
        self.assertTrue(out["dsr"]["ok"])

    def test_none_values_do_not_break_stats(self):
        out = wf.series_stats([0.02, None, 0.04, None, 0.03, 0.01], 2)
        self.assertEqual(out["n"], 4)

    def test_empty_series(self):
        out = wf.series_stats([], 2)
        self.assertEqual(out["n"], 0)
        self.assertIsNone(out["dsr"])

    def test_bootstrap_is_deterministic(self):
        xs = [0.01, -0.02, 0.03, 0.0, 0.015]
        self.assertEqual(wf.bootstrap_ci(xs), wf.bootstrap_ci(xs))
        self.assertIsNone(wf.bootstrap_ci([0.1, 0.2]))


class VerdictTest(unittest.TestCase):
    def _stats(self, lower, dsr):
        return {"ci95": [lower, 0.2], "dsr": {"ok": True, "dsr": dsr}}

    def test_passes_only_with_positive_lower_and_dsr(self):
        self.assertTrue(wf._verdict(self._stats(0.01, 0.97))["passed"])
        self.assertFalse(wf._verdict(self._stats(-0.01, 0.99))["passed"])
        self.assertFalse(wf._verdict(self._stats(0.01, 0.90))["passed"])

    def test_reasons_are_explicit(self):
        v = wf._verdict(self._stats(-0.01, 0.5))
        self.assertIn("ic_ci_lower_not_positive", v["reason"])
        self.assertIn("dsr_below_0.95", v["reason"])
        self.assertIn("ic_ci_missing", wf._verdict({})["reason"])


class QuarterDatesTest(unittest.TestCase):
    def test_four_quarters_per_year_in_order(self):
        ds = wf.quarter_dates([2024])
        self.assertEqual(ds, ["2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31"])
        self.assertEqual(len(wf.quarter_dates([2020, 2021])), 8)
        self.assertEqual(ds, sorted(ds))

    def test_month_day_cohorts_still_supported(self):
        self.assertEqual(wf.cohort_dates([2024, 2025]), ["2024-06-30", "2025-06-30"])


class WriteOutputsTest(unittest.TestCase):
    def test_writes_dated_and_summary_files(self):
        result = {"top": 118, "horizon_days": 365, "cohorts": [],
                  "summary": {}, "cohort_dates": ["2026-06-30"], "quarterly": True,
                  "ic_domain": "gate_pass", "n_trials": 10,
                  "generated_at": "2026-11-20T10:00:00+08:00"}
        with tempfile.TemporaryDirectory() as tmp:
            jp, mp = wf.write_outputs(result, Path(tmp))
            self.assertTrue(jp.exists())
            self.assertTrue(mp.exists())
            self.assertEqual(jp.name, "walkforward-2026-11-20.json")
            self.assertTrue((Path(tmp) / "analysis" / "walkforward" / "summary.md").exists())
            self.assertIn("walkforward", mp.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
