"""P0-3 独立参考实现测试：公式正确性 + 与生产链路隔离。"""
from __future__ import annotations

import unittest
from pathlib import Path

from fundana.metrics import refcalc


def _mk(days_navs, divs=None, splits=None):
    s = refcalc.RefSeries(fcode="T")
    divs = divs or {}
    splits = splits or {}
    for a, b in days_navs:
        s.points.append(refcalc.SeriesPoint(day=a, unit_nav=b, acc_nav=None,
                                            dividend=divs.get(a, 0.0),
                                            split_factor=splits.get(a, 1.0)))
    return s


class RefFormulaTest(unittest.TestCase):
    def test_chain_total_return_simple(self):
        s = _mk([("2026-01-01", 1.0), ("2026-01-02", 1.01), ("2026-01-03", 1.01 * 1.01 - 0.0)])
        r = refcalc.compute(s)
        self.assertTrue(r["ok"])
        self.assertAlmostEqual(r["total_return_pct"], (1.01 * 1.01 - 1) * 100, places=9)
        self.assertEqual(r["span_days"], 2)

    def test_dividend_return_uses_cash_and_nav(self):
        # 除息日单位净值下跌，但现金分红补偿 → 真实收益为 0
        s = _mk([("2026-01-01", 1.10), ("2026-01-02", 1.00), ("2026-01-03", 1.00)],
                 divs={"2026-01-02": 0.10})
        r = refcalc.compute(s)
        self.assertAlmostEqual(r["total_return_pct"], 0.0, places=9)

    def test_split_return_not_zero(self):
        # 1 份拆成 2 份，净值减半，另有 0.01 收益
        s = _mk([("2026-01-01", 2.00), ("2026-01-02", 1.005), ("2026-01-03", 1.005)],
                 splits={"2026-01-02": 2.0})
        r = refcalc.compute(s)
        self.assertAlmostEqual(r["total_return_pct"], (2.01 / 2.00 - 1) * 100, places=9)

    def test_max_drawdown_and_calmar(self):
        s = _mk([("2026-01-01", 1.0), ("2026-01-02", 1.10), ("2026-01-03", 0.99),
                 ("2026-01-04", 1.05)])
        r = refcalc.compute(s)
        self.assertAlmostEqual(r["mdd_dec"], 0.99 / 1.10 - 1, places=9)
        self.assertAlmostEqual(r["calmar"], r["annual_dec"] / abs(r["mdd_dec"]), places=9)

    def test_sortino_zero_when_no_downside(self):
        s = _mk([("2026-01-01", 1.0), ("2026-01-02", 1.01), ("2026-01-03", 1.02)])
        self.assertIsNone(refcalc.compute(s)["sortino"])

    def test_insufficient_points(self):
        s = _mk([("2026-01-01", 1.0), ("2026-01-02", 1.01)])
        self.assertFalse(refcalc.compute(s)["ok"])


class RefIsolationTest(unittest.TestCase):
    def test_production_code_does_not_import_refcalc(self):
        root = Path(__file__).resolve().parent.parent / "fundana"
        hits = []
        for path in root.rglob("*.py"):
            rel = path.relative_to(root).as_posix()
            if rel.startswith("metrics/refcalc") or rel == "cli.py":
                continue
            if "refcalc" in path.read_text(encoding="utf-8", errors="ignore"):
                hits.append(rel)
        self.assertEqual(hits, [], "refcalc 只能被 CLI/测试引用")

    def test_refcalc_does_not_import_production_metrics(self):
        src = (Path(__file__).resolve().parent.parent
               / "fundana" / "metrics" / "refcalc.py").read_text(encoding="utf-8")
        self.assertNotIn("from .window", src)
        self.assertNotIn("from .risk", src)
        self.assertNotIn("import window", src)


if __name__ == "__main__":
    unittest.main()
