"""覆盖率口径策略测试（Stage 6.8 · 方案 C 受控双门禁）。

全部用内存 sqlite 自建最小 schema，不碰生产库、不依赖 fund/fundana 之外的任何
模块。重点不是"能不能算百分比"，而是：

- 到期分母必须含 unknown / inferred（保守计入），不得静默排除；
- 全量 88% 保护线真的能拦住"到期 97% 但全量塌了"的日子；
- 88% 边界按 >= 判定（整数交叉相乘，不吃浮点误差）；
- 比率一律带 num/den，口径可复核。
"""
import sqlite3
import unittest

from fundana import coverage_policy as cp

BUSINESS_DATE = "2026-12-09"          # 周三
WEEKDAYS = ["2026-12-02", "2026-12-03", "2026-12-04",
            "2026-12-07", "2026-12-08", "2026-12-09"]
# 周一披露序列，末项 2026-12-07 是 business_date（12-09 周三）之前最近一个
# 应披露日：用它可以构造"按期披露、当天只是不到期"的周更基金。
MONDAYS = ["2026-10-26", "2026-11-02", "2026-11-09",
           "2026-11-16", "2026-11-23", "2026-11-30", "2026-12-07"]

SCHEMA = """
CREATE TABLE fund (
    fcode TEXT PRIMARY KEY, name TEXT, type_text TEXT, type_group TEXT,
    estab_date TEXT, company_name TEXT, fund_status TEXT, first_seen_date TEXT,
    last_seen_date TEXT, updated_at TEXT);
CREATE TABLE fund_nav_daily (
    fcode TEXT, nav_date TEXT, unit_nav REAL, acc_nav REAL, growth_pct REAL,
    nav_source TEXT, raw_sha256 TEXT, revision_no INTEGER, date_evidence TEXT,
    PRIMARY KEY (fcode, nav_date));
"""

RATIO_KEYS = ("exact_date_coverage", "expected_disclosure_coverage",
              "usable_nav_coverage", "overdue_disclosure_rate")


class Cfg:
    """最小 cfg 桩：universe.scope_params 只读 universe.grace_days/max_stale_days。"""

    def __init__(self, app=None):
        self.app = app or {}

    def get(self, *keys, default=None):
        cur = self.app
        for k in keys:
            if not isinstance(cur, dict) or k not in cur:
                return default
            cur = cur[k]
        return cur


class Harness:
    """内存库 + 造数助手。"""

    def __init__(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.cfg = Cfg({"universe": {"grace_days": 90, "max_stale_days": 365}})

    def add(self, code, navs, *, estab="2015-01-01", status="active",
            first_seen="2015-01-05", evidence="change", evidence_map=None):
        self.conn.execute(
            "INSERT OR REPLACE INTO fund (fcode, name, type_text, type_group,"
            " estab_date, fund_status, first_seen_date) VALUES (?,?,?,?,?,?,?)",
            (code, code, "债券型", "bond", estab, status, first_seen))
        for day in navs:
            ev = (evidence_map or {}).get(day, evidence)
            self.conn.execute(
                "INSERT OR REPLACE INTO fund_nav_daily (fcode, nav_date, unit_nav,"
                " nav_source, date_evidence) VALUES (?,?,?,?,?)",
                (code, day, 1.0, "test", ev))
        self.conn.commit()

    def daily(self, n, missing=0, prefix="D"):
        """n 只日更基金，前 missing 只缺 business_date 当天。"""
        for i in range(n):
            days = WEEKDAYS[:-1] if i < missing else WEEKDAYS
            self.add("%s%04d" % (prefix, i), days)

    def weekly(self, n, prefix="W", navs=None):
        """n 只周一披露的周更基金，末次净值 2026-12-07（已按期披露）。

        business_date 是周三 → 当天不在应披露日、也没有错过最近应披露日，
        因此是 not_due_calendar；这与"错过最近周五/周一"的 carryover 情形
        必须区分开（见 tests/test_stage69.py::WeeklyCarryoverDueTest）。
        """
        for i in range(n):
            self.add("%s%04d" % (prefix, i), list(navs or MONDAYS))

    def rows(self, business_date=BUSINESS_DATE):
        return cp.classify_funds(self.conn, self.cfg, business_date)

    def summary(self, business_date=BUSINESS_DATE, **kw):
        rows = self.rows(business_date)
        return cp.summarize(rows, business_date, business_date, **kw), rows


class TestDualGate(unittest.TestCase):
    def test_1_full_89_due_99_qualified(self):
        """全量 89% / 到期 98.9% → 双门禁都过。"""
        h = Harness()
        h.daily(900, missing=10)          # covered 890, due 900
        h.weekly(100)                     # 池 1000，当天不 due
        out, _ = h.summary()
        self.assertEqual(out["full_universe_size"], 1000)
        self.assertEqual(out["due_universe_size"], 900)
        self.assertEqual(out["verified_due_covered"], 890)
        self.assertEqual(out["exact_date_coverage"]["pct"], 89.0)
        self.assertEqual(out["expected_disclosure_coverage"]["pct"], 98.89)
        self.assertTrue(out["full_pass"])
        self.assertTrue(out["due_pass"])
        self.assertTrue(out["qualified"])
        self.assertEqual(out["blocked_by"], [])
        self.assertLess(out["legacy_coverage_90"]["pct"], 90.0)
        self.assertFalse(out["legacy_coverage_90"]["pass"])

    def test_2_full_87_blocks_protection_line(self):
        """全量 87% / 到期 99.1% → full 保护线拦住，blocked_by 点名。"""
        h = Harness()
        h.daily(878, missing=8)           # covered 870, due 878
        h.weekly(122)                     # 池 1000
        out, _ = h.summary()
        self.assertEqual(out["exact_date_coverage"]["pct"], 87.0)
        self.assertEqual(out["expected_disclosure_coverage"]["pct"], 99.09)
        self.assertFalse(out["full_pass"])
        self.assertTrue(out["due_pass"])
        self.assertFalse(out["qualified"])
        self.assertIn("full_coverage_below_88", out["blocked_by"])
        self.assertNotIn("due_coverage_below_97", out["blocked_by"])

    def test_3_due_96_fails(self):
        """到期 96% → due_pass=False（全量 96% 反而过 88 线）。"""
        h = Harness()
        h.daily(900, missing=36)
        out, _ = h.summary()
        self.assertEqual(out["expected_disclosure_coverage"]["pct"], 96.0)
        self.assertFalse(out["due_pass"])
        self.assertTrue(out["full_pass"])
        self.assertIn("due_coverage_below_97", out["blocked_by"])

    def test_4_unknown_schedule_in_due_denominator(self):
        """unknown_schedule（无历史、元数据正常但分类未知）计入到期分母。"""
        base = Harness()
        base.daily(100)
        out0, _ = base.summary()

        h = Harness()
        h.daily(100)
        for i in range(10):
            h.add("U%04d" % i, [], estab="2014-06-01", first_seen="2014-06-10")
        out1, rows = h.summary()
        self.assertEqual(out1["unknown_schedule_count"], 10)
        self.assertEqual(out1["due_universe_size"], out0["due_universe_size"] + 10)
        self.assertEqual(out1["unknown_or_unverified_due"],
                         out0["unknown_or_unverified_due"] + 10)
        self.assertEqual(out1["full_universe_size"], out0["full_universe_size"] + 10)
        unk = [r for r in rows if r["schedule_class"] == cp.UNKNOWN_SCHEDULE]
        self.assertEqual(len(unk), 10)
        self.assertTrue(all(r["due"] for r in unk))
        self.assertTrue(all(r["evidence_level"] == "unknown_schedule" for r in unk))
        self.assertEqual(out1["params"]["grace_excused"].get("grace_window", 0), 0)

    def test_5_inferred_weekly_counts_in_due(self):
        """只有周频间隔证据（样本薄）→ evidence_level=inferred，仍计入到期分母。"""
        monday = "2026-12-07"
        h = Harness()
        h.add("W0001", MONDAYS[:6])       # 6 次周一披露，间隔均 5 交易日
        out, rows = h.summary(monday)
        row = rows[0]
        self.assertEqual(row["schedule_class"], cp.WEEKLY)
        self.assertEqual(row["cadence_weekday"], 0)
        self.assertTrue(row["expected_on_date"])
        self.assertTrue(row["due"])
        self.assertEqual(row["evidence_level"], "inferred_schedule")
        self.assertFalse(row["verified"])
        self.assertEqual(out["due_universe_size"], 1)
        self.assertEqual(out["unknown_or_unverified_due"], 1)

    def test_6_weekly_off_cadence_not_due(self):
        """按期披露的周更基金在非披露日不算 due，且给出可读的 excluded_reason。

        注意边界：只有"最近一个应披露日已经拿到净值"才允许 not_due；
        错过最近应披露日的周更基金按 carryover_missed 计入到期分母（F-60）。
        """
        h = Harness()
        h.weekly(3)
        out, rows = h.summary()
        self.assertEqual(out["due_universe_size"], 0)
        self.assertTrue(all(r["due"] is False for r in rows))
        self.assertTrue(all(r["excluded_reason"] ==
                            "not_disclosure_day_weekly_offcadence" for r in rows))
        self.assertEqual(out["by_class"][cp.WEEKLY]["n"], 3)
        self.assertEqual(out["by_class"][cp.WEEKLY]["due"], 0)

    def test_7_gap_keeps_denominator(self):
        """当天缺口：分子减一、分母不变（就是"覆盖率掉了"而不是"池子小了"）。"""
        full = Harness()
        full.daily(10)
        out_full, _ = full.summary()
        gap = Harness()
        gap.daily(10, missing=1)
        out_gap, _ = gap.summary()
        self.assertEqual(out_full["expected_disclosure_coverage"]["den"], 10)
        self.assertEqual(out_gap["expected_disclosure_coverage"]["den"], 10)
        self.assertEqual(out_full["expected_disclosure_coverage"]["num"], 10)
        self.assertEqual(out_gap["expected_disclosure_coverage"]["num"], 9)
        self.assertEqual(out_full["due_universe_size"], out_gap["due_universe_size"])
        self.assertEqual(out_gap["unknown_or_unverified_due"], 1)

    def test_8_ratios_carry_num_den(self):
        """所有比率都有分子/分母，不允许只给百分比。"""
        h = Harness()
        h.daily(50, missing=3)
        h.weekly(10)
        out, _ = h.summary()
        for key in RATIO_KEYS:
            ratio = out[key]
            self.assertEqual(set(("num", "den", "pct")) - set(ratio), set(), key)
            self.assertIsInstance(ratio["num"], int)
            self.assertIsInstance(ratio["den"], int)
            if ratio["den"]:
                self.assertAlmostEqual(ratio["pct"],
                                       round(100.0 * ratio["num"] / ratio["den"], 2))
        self.assertEqual(out["exact_date_coverage"]["den"], out["full_universe_size"])
        self.assertEqual(out["expected_disclosure_coverage"]["den"], out["due_universe_size"])
        self.assertEqual(out["legacy_coverage_90"]["num"],
                         out["exact_date_coverage"]["num"])

    def test_9_policy_version_present(self):
        h = Harness()
        h.daily(5)
        out, _ = h.summary()
        self.assertEqual(out["policy_version"], cp.POLICY_VERSION)
        self.assertEqual(out["params"]["policy_version"], cp.POLICY_VERSION)
        self.assertEqual(cp.POLICY_VERSION, "coverage-policy-2026.12.1")
        self.assertEqual((cp.DUE_MIN, cp.FULL_MIN, cp.DATE_ANOMALY_MAX), (0.97, 0.88, 0.05))

    def test_10_full_boundary_88_passes(self):
        """全量正好 88.00% → 必须通过（>= 语义，不吃浮点误差）。"""
        h = Harness()
        h.daily(96, missing=8)            # covered 88, due 96
        h.weekly(4)                       # 池 100
        out, _ = h.summary()
        self.assertEqual(out["exact_date_coverage"]["num"], 88)
        self.assertEqual(out["exact_date_coverage"]["den"], 100)
        self.assertEqual(out["exact_date_coverage"]["pct"], 88.0)
        self.assertTrue(out["full_pass"])
        self.assertFalse(out["due_pass"])   # 到期 91.67%，另一条线的失败不掩盖

    def test_11_grace_window_excused_but_reported(self):
        """宽限期内（无净值）不计入到期分母，但必须留在全量分母并单独报数。"""
        h = Harness()
        h.daily(20)
        h.add("G0001", [], estab="2026-11-01", first_seen="2026-11-01")
        out, rows = h.summary()
        row = [r for r in rows if r["fcode"] == "G0001"][0]
        self.assertEqual(row["schedule_class"], cp.LIFECYCLE_PENDING)
        self.assertEqual(row["schedule_reason"], "within_grace")
        self.assertFalse(row["due"])
        self.assertEqual(row["excluded_reason"], "grace_window")
        self.assertEqual(out["full_universe_size"], 21)
        self.assertEqual(out["due_universe_size"], 20)
        self.assertEqual(out["params"]["grace_excused"]["grace_window"], 1)
        self.assertEqual(out["by_class"][cp.LIFECYCLE_PENDING]["n"], 1)

    def test_12_explain_difference_groups(self):
        """旧 90 全量失败 / 新 97 到期通过 → due_only_admits，并给出分组原因。"""
        h = Harness()
        h.daily(1000, missing=20)         # covered 980, due 1000 → 98%
        h.weekly(95)                      # 池 1095 → 89.5%
        out = cp.explain_difference(h.conn, h.cfg, BUSINESS_DATE)
        self.assertEqual(out["verdict"], "due_only_admits")
        self.assertEqual(out["legacy_gate_90"]["pct"], 89.5)
        self.assertFalse(out["legacy_gate_90"]["pass"])
        self.assertTrue(out["due_gate_97"]["pass"])
        groups = {g["group"]: g for g in out["groups"]}
        self.assertEqual(groups["due_covered"]["n"], 980)
        self.assertTrue(groups["due_covered"]["in_due_denominator"])
        self.assertEqual(groups["due_uncovered"]["n"], 20)
        self.assertEqual(groups["weekly_offcadence"]["n"], 95)
        self.assertFalse(groups["weekly_offcadence"]["in_due_denominator"])

    def test_13_date_anomaly_blocks(self):
        """日期异常率 6% → 第三条门禁拦住；5% 边界不算超。"""
        h = Harness()
        h.daily(900, missing=10)
        h.weekly(100)
        bad, _ = h.summary(date_anomaly_pct=0.06)
        self.assertIn("date_anomaly_above_5pct", bad["blocked_by"])
        self.assertFalse(bad["qualified"])
        edge, _ = h.summary(date_anomaly_pct=0.05)
        self.assertNotIn("date_anomaly_above_5pct", edge["blocked_by"])

    def test_14_pool_excluded_and_evidence(self):
        """被池排除者不静默消失（带 pool_excluded 原因）；unproven 证据不算到期覆盖。"""
        h = Harness()
        h.daily(10)
        h.add("L0001", ["2019-01-02"], status="liquidated")     # 清盘 → 不进池
        h.add("F0001", ["2026-12-08"], status="stale")          # 状态 stale 但近期有净值
        out, rows = h.summary()
        codes = {r["fcode"]: r for r in rows}
        self.assertFalse(codes["L0001"]["in_pool"])
        self.assertTrue(codes["L0001"]["excluded_reason"].startswith("pool_excluded:"))
        self.assertEqual(out["full_universe_size"], 11)         # 10 只 daily + stale 1 只
        self.assertIn("F0001", codes)

    def test_15_unproven_evidence_not_counted_as_covered(self):
        """净值在、但日期证据明确未证实 → 算未覆盖，且与 legacy 区分。"""
        h = Harness()
        h.add("A0001", WEEKDAYS, evidence="change")
        h.add("A0002", WEEKDAYS, evidence_map={BUSINESS_DATE: "flat_unproven"})
        out, rows = h.summary()
        self.assertEqual(out["exact_date_coverage"]["num"], 2)   # 全量口径只看有没有
        self.assertEqual(out["verified_due_covered"], 1)         # 到期口径要求证实
        self.assertEqual(out["unknown_or_unverified_due"], 1)
        self.assertEqual(out["params"]["evidence_mix"]["unproven"], 1)

    def test_16_legacy_evidence_is_not_unproven(self):
        """0053 之前的老行（NULL 证据）不算未证实，否则所有历史日覆盖率都会归零。"""
        h = Harness()
        h.daily(10)
        h.conn.execute("UPDATE fund_nav_daily SET date_evidence=NULL")
        h.conn.commit()
        out, rows = h.summary()
        self.assertEqual(out["params"]["evidence_mix"]["legacy"], 10)
        self.assertEqual(out["exact_date_coverage"]["pct"], 100.0)
        self.assertEqual(out["unknown_or_unverified_due"], 0)
        self.assertTrue(out["due_pass"])

    def test_17_evaluate_day_wires_navcadence_and_report(self):
        """evaluate_day 会跑 navcadence.evaluate + universe.coverage_report 做同源复核。"""
        h = Harness()
        h.daily(100, missing=2)
        h.weekly(2)
        out = cp.evaluate_day(h.conn, h.cfg, BUSINESS_DATE)
        self.assertEqual(out["policy_version"], cp.POLICY_VERSION)
        check = out["params"]["cross_check"]
        self.assertNotIn("error", check)
        self.assertNotIn("report_error", check)
        self.assertTrue(check["match"]["exact"], check)
        self.assertTrue(check["match"]["expected"], check)
        self.assertTrue(check["match"]["pool"], check)
        self.assertEqual(check["publish_coverage_pct"], 96.08)
        self.assertTrue(check["publish_qualified"])

    def test_18_larger_grace_does_not_hide_funds(self):
        """扩大 grace_days 只改变"谁被缓期"，池子分母与报数不缩水。"""
        h = Harness()
        h.daily(20)
        h.add("G0002", [], estab="2026-08-01", first_seen="2026-08-01")
        tight, _ = h.summary()
        rows = cp.classify_funds(h.conn, h.cfg, BUSINESS_DATE, grace_days=200,
                                 new_fund_days=200)
        out_loose = cp.summarize(rows, BUSINESS_DATE, BUSINESS_DATE,
                                 params={"grace_days": 200})
        self.assertEqual(tight["full_universe_size"], out_loose["full_universe_size"])
        self.assertEqual(tight["full_universe_size"], 21)
        # 宽限期变宽只会让更多缺口被"缓期"，同时如实抬高 pending 计数
        self.assertGreaterEqual(out_loose["params"]["grace_excused"].get("grace_window", 0),
                                tight["params"]["grace_excused"].get("grace_window", 0))
        self.assertEqual(out_loose["by_class"][cp.LIFECYCLE_PENDING]["n"], 1)
        self.assertEqual(out_loose["params"]["grace_days"], 200)


if __name__ == "__main__":
    unittest.main()
