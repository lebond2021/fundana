"""F-46 / F-47 独立参考实现对照。

本文件的参考公式**不复用** fundana.metrics.risk / window 的任何计算函数：
每个期望值都在这里用最直白的定义重算一遍（wealth 连乘、样本标准差、峰谷回撤、
下行偏差），再与被测实现比较。这样公式写错时两边不会一起错。

覆盖：确定性序列、分红、拆分、缺失观测、跨缺口、零回撤、零波动、固定种子随机性质。
"""
from __future__ import annotations

import math
import random
import unittest

from fundana.metrics import risk, window

RF = 0.0164
BASIS_DAYS = 365.25
TRADING = 252


# ---------- 独立参考实现（只依赖 math） ----------

def ref_wealth(returns):
    w = 1.0
    for r in returns:
        w *= (1.0 + r)
    return w


def ref_freq(n, span_days, trading=TRADING):
    years = span_days / BASIS_DAYS
    return max(1.0, min(float(trading), n / years)) if years > 0 else 1.0


def ref_annual(returns, span_days):
    return ref_wealth(returns) ** (BASIS_DAYS / span_days) - 1.0


def ref_vol(returns, span_days):
    n = len(returns)
    mu = sum(returns) / n
    var = sum((r - mu) ** 2 for r in returns) / (n - 1)
    return math.sqrt(var) * math.sqrt(ref_freq(n, span_days))


def ref_mdd(returns):
    w = 1.0
    peak = 1.0
    worst = 0.0
    for r in returns:
        w *= (1.0 + r)
        peak = max(peak, w)
        worst = max(worst, 1.0 - w / peak)
    return worst


def ref_mar_per(mar, freq):
    return (1.0 + mar) ** (1.0 / freq) - 1.0


def ref_downside_dev(returns, span_days, mar):
    freq = ref_freq(len(returns), span_days)
    mp = ref_mar_per(mar, freq)
    sq = sum(min(r - mp, 0.0) ** 2 for r in returns) / len(returns)
    return math.sqrt(sq) * math.sqrt(freq)


def ref_sortino(returns, span_days, mar):
    dd = ref_downside_dev(returns, span_days, mar)
    if dd == 0:
        return None
    return (ref_annual(returns, span_days) - mar) / dd


def ref_sharpe(returns, span_days, rf=RF):
    vol = ref_vol(returns, span_days)
    if vol == 0:
        return None
    return (ref_annual(returns, span_days) - rf) / vol


class ReferenceFormulaTest(unittest.TestCase):
    """指标公式的独立复算（不涉及窗口/净值解析）。"""

    def setUp(self):
        random.seed(20261210)
        # 交易日收益：小幅正漂移 + 噪声，避免封顶与零分母
        self.returns = [round(random.gauss(0.0004, 0.0016), 6) for _ in range(260)]
        self.span = 365

    def test_total_and_annual(self):
        out = risk.compute(self.returns, self.span, risk_free_rate=RF, mar=0.0, period_days=365)
        self.assertAlmostEqual(out["total_return_pct"] / 100.0,
                               ref_wealth(self.returns) - 1.0, places=12)
        self.assertAlmostEqual(out["annual_dec"], ref_annual(self.returns, self.span), places=12)

    def test_volatility_and_sharpe(self):
        out = risk.compute(self.returns, self.span, risk_free_rate=RF, mar=0.0, period_days=365)
        self.assertAlmostEqual(out["vol_dec"], ref_vol(self.returns, self.span), places=12)
        self.assertAlmostEqual(out["raw_sharpe"], ref_sharpe(self.returns, self.span), places=10)
        self.assertAlmostEqual(out["freq"], ref_freq(len(self.returns), self.span), places=12)

    def test_drawdown_and_calmar(self):
        out = risk.compute(self.returns, self.span, risk_free_rate=RF, mar=0.0, period_days=365)
        mdd = ref_mdd(self.returns)
        self.assertAlmostEqual(out["mdd_dec"], mdd, places=12)
        self.assertAlmostEqual(out["raw_calmar"], ref_annual(self.returns, self.span) / mdd, places=10)

    def test_sortino_mar_zero(self):
        out = risk.compute(self.returns, self.span, risk_free_rate=RF, mar=0.0, period_days=365)
        self.assertAlmostEqual(out["raw_sortino"], ref_sortino(self.returns, self.span, 0.0), places=10)
        # mar=0 时每期目标收益就是 0：正收益不得被算成"下行"
        self.assertEqual(out["mar_per"], 0.0)

    def test_sortino_mar_equals_rf_uses_same_hurdle(self):
        """MAR 同时进分子与分母：与参考式一致，且不再等于"分子扣 rf、分母按 0"。"""
        out = risk.compute(self.returns, self.span, risk_free_rate=RF, mar=RF, period_days=365)
        self.assertAlmostEqual(out["raw_sortino"], ref_sortino(self.returns, self.span, RF), places=10)
        freq = ref_freq(len(self.returns), self.span)
        self.assertAlmostEqual(out["mar_per"], ref_mar_per(RF, freq), places=14)
        legacy = (ref_annual(self.returns, self.span) - RF) / ref_downside_dev(self.returns, self.span, 0.0)
        self.assertGreater(abs(out["raw_sortino"] - legacy), 1e-6)  # 口径确实变了

    def test_zero_drawdown_is_undefined_not_penalised(self):
        out = risk.compute([0.001] * 60, 90, risk_free_rate=RF, mar=0.0, period_days=90)
        self.assertEqual(out["mdd_dec"], 0.0)
        self.assertIsNone(out["calmar_dec"])
        self.assertIn("zero_drawdown", out["undefined_reasons"])

    def test_zero_volatility(self):
        out = risk.compute([0.0] * 60, 90, risk_free_rate=RF, mar=0.0, period_days=90)
        self.assertEqual(out["vol_dec"], 0.0)
        self.assertIsNone(out["sharpe"])
        self.assertIn("zero_volatility", out["undefined_reasons"])

    def test_random_walk_property(self):
        """固定种子的随机游走：6 个指标同时与参考实现对齐。"""
        rnd = random.Random(7)
        rs = [rnd.uniform(-0.01, 0.012) for _ in range(400)]
        span = 500
        out = risk.compute(rs, span, risk_free_rate=RF, mar=0.002, period_days=400)
        self.assertAlmostEqual(out["total_return_pct"] / 100.0, ref_wealth(rs) - 1.0, places=12)
        self.assertAlmostEqual(out["annual_dec"], ref_annual(rs, span), places=12)
        self.assertAlmostEqual(out["vol_dec"], ref_vol(rs, span), places=12)
        self.assertAlmostEqual(out["mdd_dec"], ref_mdd(rs), places=12)
        self.assertAlmostEqual(out["raw_sharpe"], ref_sharpe(rs, span), places=10)
        self.assertAlmostEqual(out["raw_sortino"], ref_sortino(rs, span, 0.002), places=10)


class ReturnSeriesReconstructionTest(unittest.TestCase):
    """F-46：收益序列还原契约（零补齐、跨缺口、基期、分红、拆分）。"""

    def _row(self, d, unit, acc=None, g=None):
        return window.NavRow(d, unit, acc, g)

    def test_missing_growth_and_no_nav_is_dropped_not_zero(self):
        anchor = self._row("2026-01-02", 1.0, 1.0, None)
        # 10 行里只缺 1 行：growth 覆盖率 90% 仍走日增长率口径
        rows = [self._row("2026-01-05", 1.001, 1.001, 0.1),
                self._row("2026-01-06", None, None, None)]
        rows += [self._row("2026-01-%02d" % d, 1.001, 1.001, 0.1) for d in range(7, 15)]
        win = window.Window(30, rows, anchor.nav_date, "2026-01-07", "2026-01-05",
                            anchor_row=anchor)
        returns, basis, _proxy = window.resolve_returns(win)
        self.assertEqual(basis, "daily_growth_pct")
        self.assertEqual(len(returns), 9)          # 10 行里缺 1 行：没有被补成 0
        self.assertEqual(win.dropped_obs, 1)
        self.assertNotIn(0.0, returns)
        self.assertAlmostEqual(returns[-1], 0.001, places=12)

    def test_cross_gap_uses_level_difference(self):
        rows = [self._row("2026-01-05", 1.0, None, 0.001),
                self._row("2026-01-06", None, None, None),
                self._row("2026-01-07", 1.02, None, 0.0)]
        win = window.Window(30, rows, None, "2026-01-07", "2026-01-05")
        returns, _basis, _proxy = window.resolve_returns(win)
        # 第二个观测的 growth 是伪零（净值从 1.0 涨到 1.02），按水平差还原整段 2%
        self.assertAlmostEqual(returns[-1], 0.02, places=12)

    def test_first_row_without_anchor_yields_no_return(self):
        rows = [self._row("2026-01-05", 1.0, 1.0, 5.0),
                self._row("2026-01-06", 1.01, 1.01, 1.0)]
        win = window.Window(30, rows, None, "2026-01-06", "2026-01-05")
        returns, _basis, _proxy = window.resolve_returns(win)
        self.assertEqual(len(returns), 1)
        self.assertAlmostEqual(returns[0], 0.01, places=12)
        self.assertEqual(win.base_date, "2026-01-05")
        self.assertEqual(win.dropped_obs, 1)

    def test_dividend_reconstruction_beats_price_change(self):
        """acc = unit + 累计现金分红时，Δacc 隐含的分红是 0.050，总收益 +3%。

        口径必须写清楚（Stage 6.9 §5.2）：本用例 prev unit=1.000/acc=1.000，
        cur unit=0.980/acc=1.030。
          Δnav = -0.020，Δacc = +0.030
          若 acc 是"单位净值 + 累计现金分红"，则每份分红 D = Δacc - Δnav = 0.050
          总收益 = (0.980 + 0.050)/1.000 - 1 = +3%
        reconstruct_return 走的是 Δacc/prev.unit_nav = 0.030，恰好等于上式，
        因此 +3% 是对的；旧 docstring 写"每份 0.030 → +1%"是错的（那要求 acc=1.010）。
        """
        prev = self._row("2026-06-01", 1.000, 1.000, None)
        cur = self._row("2026-06-02", 0.980, 1.030, None)
        self.assertAlmostEqual(window.reconstruct_return(cur, prev), 0.03, places=12)
        d = (cur.acc_nav - prev.acc_nav) - (cur.unit_nav - prev.unit_nav)
        self.assertAlmostEqual(d, 0.05, places=12)
        self.assertAlmostEqual((cur.unit_nav + d) / prev.unit_nav - 1.0, 0.03, places=12)
        price_only = cur.unit_nav / prev.unit_nav - 1.0
        self.assertAlmostEqual(price_only, -0.02, places=12)

    def test_dividend_of_0030_yields_one_percent(self):
        """同样的 -0.020 价格跌幅，若 acc 只到 1.010（分红 0.030），总收益是 +1%。

        这条用例存在的意义：累计净值的变化量不是分红本身，Δacc 与 Δnav 的差才是。
        把"两个 acc 点相减"直接当分红再投资收益，会在分红与净值下跌同时发生时
        系统性高估收益。
        """
        prev = self._row("2026-06-01", 1.000, 1.000, None)
        cur = self._row("2026-06-02", 0.980, 1.010, None)
        self.assertAlmostEqual(window.reconstruct_return(cur, prev), 0.01, places=12)
        d = (cur.acc_nav - prev.acc_nav) - (cur.unit_nav - prev.unit_nav)
        self.assertAlmostEqual(d, 0.03, places=12)

    def test_multiple_dividends_compound(self):
        """连续两次分红：单步收益是"分红按除息净值再投资"口径，链式必须自洽。

        数据：1.000/1.000 → 0.980/1.030（D=0.050）→ 0.970/1.040（D=0.020）。
        单步收益 = Δacc / prev.unit_nav：
          step1 = 0.030/1.000 = +3.0000%
          step2 = 0.010/0.980 = +1.0204%
        链式 = 1.03 × 1.010204 − 1 = +4.051%，等于"1 份 → 除息日按 0.980 再投资
        0.05102 份 → 第二步按 (0.970+0.020)/0.980 计价"的真实结果。

        注意这不是 Δacc/acc_0 = 0.040/1.000 = +4.000%：后者假设分红以现金持有、
        不参与再投资。两种口径都合法，差别只在分红处理；本系统采用再投资口径
        （与复权净值一致），因此不能把"两个累计净值点相减"当收益。
        """
        r1 = self._row("2026-06-01", 1.000, 1.000, None)
        r2 = self._row("2026-06-02", 0.980, 1.030, None)
        r3 = self._row("2026-06-03", 0.970, 1.040, None)
        a = window.reconstruct_return(r2, r1)
        b = window.reconstruct_return(r3, r2)
        self.assertAlmostEqual(a, 0.03, places=12)
        self.assertAlmostEqual(b, 0.010 / 0.980, places=12)
        chained = (1.0 + a) * (1.0 + b) - 1.0
        # 与"1 份 + 再投资"的份额路径一致
        shares = 1.0 + (0.050 / 0.980)
        self.assertAlmostEqual(chained, shares * (0.970 + 0.020) / 1.0 - 1.0, places=12)
        # 与简单累计（现金不再投资）不同，差异必须能被解释
        self.assertAlmostEqual(r3.acc_nav / r1.acc_nav - 1.0, 0.04, places=12)
        self.assertGreater(chained, 0.04)

    def test_split_kind_separates_clean_and_unproven(self):
        """拆分因子必须可判定：标准因子 clean，奇怪比例 unproven（不静默记 0）。"""
        self.assertEqual(window.split_kind(0.5), "clean")
        self.assertEqual(window.split_kind(1.0 / 3.0), "clean")
        self.assertEqual(window.split_kind(0.7), "unproven")
        self.assertIsNone(window.split_kind(1.0))

    def test_split_is_not_a_loss(self):
        prev = self._row("2026-06-01", 2.0000, 2.5000, None)
        cur = self._row("2026-06-02", 1.0000, 1.2500, 0.0)
        self.assertAlmostEqual(window.split_ratio(cur, prev), 0.5, places=12)
        self.assertAlmostEqual(window.reconstruct_return(cur, prev), 0.0, places=12)
        win = window.Window(30, [prev, cur], prev.nav_date, "2026-06-02", "2026-05-01")
        returns, _basis, _proxy = window.resolve_returns(win)
        self.assertAlmostEqual(returns[-1], 0.0, places=12)

    def test_price_proxy_quality_is_flagged(self):
        self.assertEqual(window.basis_quality("daily_growth_pct"), "primary")
        self.assertEqual(window.basis_quality("accum_proxy"), "proxy_accum")
        self.assertEqual(window.basis_quality("price_return_proxy"), "proxy_price")
        self.assertEqual(window.basis_quality("none"), "none")

    def test_return_span_shorter_than_window_span(self):
        rows = [self._row("2026-03-01", 1.0, 1.0, 0.001),
                self._row("2026-03-02", 1.001, 1.001, 0.001)]
        win = window.Window(90, rows, "2026-01-01", "2026-03-02", "2025-12-02")
        win.base_date = "2026-03-01"
        self.assertGreater(win.span_days, win.return_span_days)
        self.assertEqual(win.return_span_days, 1)


if __name__ == "__main__":
    unittest.main()
