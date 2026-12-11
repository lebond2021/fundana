"""赎回费与持有成本证据语义（Stage 6.11 §12.3）。

背景：旧 `holding.redemption_rate` 把"持有满 1 年"当成无条件免赎回费，与生产阶梯表冲突——
`fund_fee_meta` 里 753 只基金在 365 天档位仍收赎回费（000004 在 365–729 天为 0.05%）。
新语义：只按真实阶梯表取档，没有覆盖该天数的档位一律 None（未知），不用 0 冒充免费。
"""
import unittest

from fundana.fees import holding


REAL_000004 = [{"days_lo": 0, "days_hi": 6, "rate_pct": 1.5},
               {"days_lo": 7, "days_hi": 29, "rate_pct": 0.75},
               {"days_lo": 30, "days_hi": 364, "rate_pct": 0.1},
               {"days_lo": 365, "days_hi": 729, "rate_pct": 0.05},
               {"days_lo": 730, "days_hi": None, "rate_pct": 0.0}]


class RedemptionEvidenceTest(unittest.TestCase):
    def test_default_redemption_is_unknown_not_zero(self):
        row = holding.holding_cost(0.40, 0.80, True, 365)
        self.assertIsNone(row["redemption_pct"])
        self.assertIsNone(row["redemption_amortized_pct"])
        self.assertIsNone(row["total_with_redemption_pct"])
        # 门槛口径不受影响：total_pct 仍只含持续持有成本 + 申购费摊薄
        self.assertAlmostEqual(row["total_pct"], 0.48)

    def test_six_horizons_with_real_tiers(self):
        prof = holding.cost_profile(0.40, 0.80, True, redemption_tiers=REAL_000004)
        self.assertEqual(sorted(prof), [30, 90, 180, 365, 1095, 1825])
        self.assertAlmostEqual(prof[30]["redemption_pct"], 0.1)
        self.assertAlmostEqual(prof[365]["redemption_pct"], 0.05)
        self.assertEqual(prof[1825]["redemption_pct"], 0.0)

    def test_tiers_stopping_at_365_leave_long_horizons_unknown(self):
        tiers = [{"days_lo": 0, "days_hi": 6, "rate_pct": 1.5},
                 {"days_lo": 7, "days_hi": 365, "rate_pct": 0.5}]
        prof = holding.cost_profile(0.40, 0.80, True, redemption_tiers=tiers)
        self.assertAlmostEqual(prof[180]["redemption_pct"], 0.5)
        # §12.3：档位上界含（与 fees.model._in_days 一致），365 天落在 7–365 档
        self.assertAlmostEqual(prof[365]["redemption_pct"], 0.5)
        self.assertIsNone(prof[1095]["redemption_pct"])
        self.assertIsNone(prof[1095]["total_with_redemption_pct"])
        # 档位表止于 364 天时，365 天起就没有覆盖 → 未知，不再默认免费
        short = [{"days_lo": 0, "days_hi": 6, "rate_pct": 1.5},
                 {"days_lo": 7, "days_hi": 364, "rate_pct": 0.1}]
        prof2 = holding.cost_profile(0.40, 0.80, True, redemption_tiers=short)
        self.assertIsNone(prof2[365]["redemption_pct"])
        self.assertIsNone(prof2[1825]["redemption_pct"])

    def test_no_tier_table_marks_every_horizon_unknown(self):
        prof = holding.cost_profile(0.40, None, None)
        for h in (30, 90, 180, 365, 1095, 1825):
            self.assertIsNone(prof[h]["redemption_pct"])
        # 持续持有成本仍可算（经常性 0.40，无申购费）
        self.assertAlmostEqual(prof[365]["total_pct"], 0.40)

    def test_redemption_never_enters_gate_total(self):
        # 同一持仓情景，无论赎回费已知还是未知，总成本口径完全一致
        a = holding.holding_cost(0.40, 0.80, True, 365, redemption_pct=0.05)
        b = holding.holding_cost(0.40, 0.80, True, 365)
        self.assertAlmostEqual(a["total_pct"], b["total_pct"])
        self.assertAlmostEqual(a["total_with_redemption_pct"], a["total_pct"] + 0.05)


class ClosedPeriodFundTest(unittest.TestCase):
    """定期开放/封闭期基金：档位按"是否同一开放期/是否满一个封闭期"划分，没有天数上下界。

    生产样本 003269（1.5% 同一开放期<7日 / 0.25% ≥7日 / 0% 跨开放期）、004503、005455 都属此类。
    旧实现 first-match 会把 365 天命中 1.5%，新实现必须返回 None（天数无法判定费率）。
    """

    TIERS = [{"days_lo": None, "days_hi": None, "rate_pct": 1.5},
             {"days_lo": 7, "days_hi": None, "rate_pct": 0.25},
             {"days_lo": None, "days_hi": None, "rate_pct": 0.0}]

    def test_day_boundless_tiers_are_unknown(self):
        self.assertIsNone(holding.redemption_rate([{"days_lo": None, "days_hi": None,
                                                    "rate_pct": 1.5},
                                                  {"days_lo": None, "days_hi": None,
                                                   "rate_pct": 0.0}], 365))
        prof = holding.cost_profile(0.40, 0.80, True, redemption_tiers=self.TIERS)
        # 只剩 7–∞ 那档可判 → 365 天命中 0.25（真实合同"持有满7日"条款），而不是 1.5
        self.assertAlmostEqual(prof[365]["redemption_pct"], 0.25)


if __name__ == "__main__":
    unittest.main()
