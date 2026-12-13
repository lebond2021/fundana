"""F-94 交付闸：缩放报价基金的派生分红、同日 split+dividend 双计都不得进收益链。

影子对照（audit/2026-12-api-audit/stage617/f94_shadow.md）实测：没有这两道闸时
26 只基金被改错，511380 的 365d 收益从 -10.18% 虚增到 +102.61%。
"""
import sqlite3
import unittest

from fundana.metrics import totalreturn as tr


def _conn(unit: float, acc: float, *, div: float | None = None,
          split: float | None = None, day: str = "2026-06-30",
          div_status: str = "VENDOR_CONSISTENT",
          split_status: str = "DERIVED_SERIES",
          series: list[tuple[str, float, float]] | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE fund_nav_daily(fcode TEXT, nav_date TEXT, unit_nav REAL,
                                    acc_nav REAL, growth_pct REAL, date_evidence TEXT);
        CREATE TABLE fund_corporate_action(action_id TEXT PRIMARY KEY, fcode TEXT,
            event_type TEXT, ex_date TEXT, cash_per_unit REAL, split_factor REAL,
            verification_status TEXT, unit_basis TEXT);
    """)
    rows = series or [(d, unit, acc) for d in
                      ("2026-06-01", "2026-06-15", "2026-06-29")]
    for d, u, a in rows:
        conn.execute("INSERT INTO fund_nav_daily VALUES(?,?,?,?,?,?)",
                     ("000001", d, u, a, 0.0, "change"))
    if div is not None:
        conn.execute("INSERT INTO fund_corporate_action VALUES('a1','000001','dividend',?,?,NULL,"
                     "?,'post_split')", (day, div, div_status))
    if split is not None:
        conn.execute("INSERT INTO fund_corporate_action VALUES('a2','000001','split',?,NULL,?,"
                     "?,'pre_split')", (day, split, split_status))
    conn.commit()
    return conn


class ScaledQuoteGuardTest(unittest.TestCase):
    def test_scaled_quote_fund_dividend_is_ignored(self):
        # 单位净值 0.01 / 累计净值 1.0 → 累计是缩放副本，Δacc−Δnav 不是分红
        conn = _conn(0.01, 1.0, div=0.02)
        meta: dict[str, int] = {}
        ev = tr.load_events(conn, "000001", "2026-01-01", "2026-12-31", meta=meta)
        self.assertEqual(ev, {})
        self.assertEqual(meta.get("ignored_scaled_dividends"), 1)

    def test_independent_accum_fund_dividend_is_kept(self):
        conn = _conn(1.2, 1.5, div=0.02)   # VENDOR_CONSISTENT
        
        meta: dict[str, int] = {}
        ev = tr.load_events(conn, "000001", "2026-01-01", "2026-12-31", meta=meta)
        self.assertEqual(ev.get("2026-06-30"), (0.02, 1.0))
        self.assertEqual(meta, {})


class SplitDividendSameDayGuardTest(unittest.TestCase):
    def test_derived_split_loses_to_same_day_dividend(self):
        # 005817 形态：派现砸低净值，解析器把同一处下跌读成拆分因子 1.0987
        conn = _conn(1.2, 1.5, div=0.5, split=2.0)
        meta: dict[str, int] = {}
        ev = tr.load_events(conn, "000001", "2026-01-01", "2026-12-31", meta=meta)
        self.assertEqual(ev.get("2026-06-30"), (0.5, 1.0))
        self.assertEqual(meta.get("ignored_derived_splits"), 1)

    def test_vendor_declared_split_and_dividend_both_kept(self):
        conn = _conn(1.2, 1.5, div=0.5, split=2.0, split_status="VENDOR_DECLARED")
        ev = tr.load_events(conn, "000001", "2026-01-01", "2026-12-31")
        self.assertEqual(ev.get("2026-06-30"), (0.5, 2.0))

    def test_derived_dividend_alone_is_not_a_fact(self):
        # 009605 形态：派生分红 0.0373，但当天 unit 与 acc 同幅下跌，没有分配
        conn = _conn(1.2, 1.5, div=0.0373, div_status="DERIVED_SERIES",
                     series=[("2026-06-26", 1.0892, 1.2846),
                             ("2026-06-30", 1.0888, 1.2842)])
        meta: dict[str, int] = {}
        ev = tr.load_events(conn, "000001", "2026-01-01", "2026-12-31", meta=meta)
        self.assertEqual(ev, {})
        self.assertEqual(meta.get("ignored_derived_dividends"), 1)

    def test_derived_dividend_confirmed_by_accum_identity_is_kept(self):
        # 519161 形态：派生 0.054，累计恒等式 (1.7417−1.7589)−(1.0725−1.1437)=0.054 吻合
        conn = _conn(1.2, 1.5, div=0.054, div_status="DERIVED_SERIES",
                     series=[("2026-06-26", 1.1437, 1.7589),
                             ("2026-06-30", 1.0725, 1.7417)])
        meta: dict[str, int] = {}
        ev = tr.load_events(conn, "000001", "2026-01-01", "2026-12-31", meta=meta)
        self.assertEqual(ev.get("2026-06-30"), (0.054, 1.0))
        self.assertEqual(meta, {})

    def test_split_only_day_still_applies(self):
        conn = _conn(0.6, 1.2, split=2.0)
        ev = tr.load_events(conn, "000001", "2026-01-01", "2026-12-31")
        self.assertEqual(ev.get("2026-06-30"), (0.0, 2.0))


if __name__ == "__main__":
    unittest.main()
