"""运行上下文与基金池口径（第三阶段 P0-01 / P0-02）回归测试。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fundana import db, runcontext, universe


class StubCfg:
    def __init__(self, root: Path, universe: dict | None = None):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"
        self.report_root = root / "reports"
        self.freeze_dir = root / "freeze"
        self.code_version = "0.1.0"
        self._universe = universe or {}

    def get(self, *keys, default=None):
        if keys[:1] == ("universe",):
            return self._universe
        return default


def row(**kw):
    base = {"fcode": "A", "estab_date": "2015-01-01", "fund_status": "active",
            "first_seen_date": "2020-01-01", "first_nav": "2015-01-05",
            "last_nav": "2026-12-04", "nav_on_date": 1}
    base.update(kw)
    return base


class ClassifyTest(unittest.TestCase):
    """分类规则必须逐条可解释，且不能用分母掩盖缺口。"""

    def test_liquidated_and_merged_excluded(self):
        self.assertEqual(runcontext.classify(row(fund_status="liquidated"),
                                             "2026-12-08", 90, 365),
                         (False, "lifecycle_liquidated"))
        self.assertEqual(runcontext.classify(row(fund_status="merged"),
                                             "2026-12-08", 90, 365),
                         (False, "lifecycle_merged"))

    def test_not_yet_effective(self):
        """未来成立日只有核验过才能排除（D-105 B）。

        未核验的成立日多是供应商占位（例如 2027-01-01 一批 19 只），
        拿它排除等于用没核实的日期抬高覆盖率，所以先进池并标 unknown_lifecycle；
        有出处（官方公告/核验记录）才按 not_yet_effective 移出分母。
        """
        self.assertEqual(runcontext.classify(row(estab_date="2026-12-20"),
                                             "2026-12-08", 90, 365),
                         (True, "estab_future_unverified"))
        self.assertEqual(runcontext.classify(
            row(estab_date="2026-12-20", estab_source="official:2026-12-05 发行公告"),
            "2026-12-08", 90, 365), (False, "not_yet_effective"))
        self.assertEqual(runcontext.classify(
            row(estab_date="2026-12-20", estab_verified_at="2026-12-06T10:00:00+08:00"),
            "2026-12-08", 90, 365), (False, "not_yet_effective"))

    def test_discovered_today_excluded_but_next_day_included(self):
        # 本轮新入库的基金不能当场改变分母：fuse 写库发生在 metrics 之后、
        # screen 之前，旧实现正是因此让 12-07 覆盖率从 94.0% 掉到 88.5%。
        r = row(first_seen_date="2026-12-08", estab_date="2026-01-05",
                first_nav="2026-01-06", last_nav="2026-12-07")
        self.assertEqual(runcontext.classify(r, "2026-12-08", 90, 365),
                         (False, "discovered_today"))
        self.assertEqual(runcontext.classify(r, "2026-12-09", 90, 365),
                         (True, "included"))

    def test_new_fund_without_nav_counts_as_gap(self):
        # 成立 30 天、还没有任何净值：计入分母（真实缺口），不能靠排除掩盖。
        self.assertEqual(runcontext.classify(
            row(estab_date="2026-11-10", first_nav=None, last_nav=None, nav_on_date=0),
            "2026-12-08", 90, 365), (True, "grace_new_fund"))

    def test_never_had_nav_outside_grace_counts_as_gap(self):
        """成立三年、从没净值：这是真缺口，必须进分母。

        C 批 F-04/F-05 改了这条契约：旧实现把它排除，等于"先剔除缺数据的
        基金再算覆盖率"，90% 门槛永远达标，236 只新基金于是永久消失。
        """
        self.assertEqual(runcontext.classify(
            row(estab_date="2023-01-05", first_nav=None, last_nav=None, nav_on_date=0),
            "2026-12-08", 90, 365), (True, "no_nav_never"))
        got = universe.classify(
            row(estab_date="2023-01-05", first_nav=None, last_nav=None, nav_on_date=0),
            "2026-12-08", 90, 365)
        self.assertEqual(got["pool"], universe.POOL_SHOULD_DISCLOSE)
        self.assertEqual(got["disclosure_expected"], "yes")

    def test_unknown_lifecycle_is_tracked_not_condemned(self):
        """estab 缺失 + 从没净值：状态明确标 unknown，但仍计入应披露分母。

        两次修订的取舍：先把它们放进监控池（不进分母），发现这恰好等于
        "靠元数据缺失把 90% 门槛做上去"（D1 明令禁止），于是改为进分母、
        单列 unknown 统计并报冲突——宁可覆盖率难看，也不让基金静默消失。
        """
        got = universe.classify(
            row(estab_date=None, first_nav=None, last_nav=None, nav_on_date=0),
            "2026-12-08", 90, 365)
        self.assertEqual(got["included"], 1)
        self.assertEqual(got["pool"], universe.POOL_UNKNOWN)
        self.assertEqual(got["disclosure_expected"], "unknown")
        self.assertEqual(got["lifecycle_state"], "unknown_lifecycle")
        self.assertEqual(runcontext.classify(
            row(estab_date=None, first_nav=None, last_nav=None, nav_on_date=0),
            "2026-12-08", 90, 365), (True, "unknown_lifecycle"))

    def test_stale_beyond_limit_excluded(self):
        self.assertEqual(runcontext.classify(row(last_nav="2024-01-01"),
                                             "2026-12-08", 90, 365),
                         (False, "stale_no_nav"))

    def test_grace_boundary_is_inclusive(self):
        self.assertEqual(runcontext.classify(
            row(estab_date="2026-09-09", first_nav=None, last_nav=None, nav_on_date=0),
            "2026-12-08", 90, 365), (True, "grace_new_fund"))
        # 宽限期满当天（第 91 天）起计入应披露池：缺的就是真缺口
        self.assertEqual(runcontext.classify(
            row(estab_date="2026-09-08", first_nav=None, last_nav=None, nav_on_date=0),
            "2026-12-08", 90, 365), (True, "no_nav_never"))


class ScopeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = StubCfg(Path(self.tmp.name))
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _fund(self, code, **kw):
        cols = {"fcode": code, "name": code, "type_group": "bond", "identity_status": "ok",
                "fund_status": "active", "estab_date": "2015-01-01",
                "first_seen_date": "2020-01-01"}
        cols.update(kw)
        keys = ",".join(cols)
        marks = ",".join("?" * len(cols))
        self.conn.execute("INSERT INTO fund(%s) VALUES(%s)" % (keys, marks),
                          tuple(cols.values()))

    def _nav(self, code, d, v=1.0):
        self.conn.execute(
            "INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, acc_nav, growth_pct, nav_source)"
            " VALUES(?,?,?,?,?,?)", (code, d, v, v, 0.0, "em_b1"))

    def test_scope_persists_reason_for_every_fund(self):
        self._fund("A")
        self._fund("B", fund_status="liquidated")
        self._fund("C", first_seen_date="2026-12-08")
        self._fund("D", estab_date="2026-11-20")
        for code in ("A", "C"):
            self._nav(code, "2026-12-07")
        self.conn.commit()
        scope = runcontext.build_scope(self.conn, self.cfg, "2026-12-08", ["bond"])
        self.assertEqual(scope["included"], ["A", "D"])
        self.assertEqual(scope["by_reason"],
                         {"included": 1, "lifecycle_liquidated": 1,
                          "discovered_today": 1, "grace_new_fund": 1})
        rows = {r["fcode"]: dict(r) for r in self.conn.execute(
            "SELECT fcode, included, reason, last_nav_date FROM universe_scope"
            " WHERE business_date=?", ("2026-12-08",))}
        self.assertEqual(sorted(rows), ["A", "B", "C", "D"])
        self.assertEqual(rows["B"]["included"], 0)
        self.assertEqual(rows["B"]["reason"], "lifecycle_liquidated")
        self.assertEqual(rows["D"]["included"], 1)
        self.assertEqual(rows["D"]["reason"], "grace_new_fund")

    def test_universe_expansion_regression(self):
        """新增基金不得在当轮改变分母：day1 排除，day2 有净值后纳入。"""
        for i in range(9):
            self._fund("OLD%02d" % i)
            self._nav("OLD%02d" % i, "2026-12-07")
        self._fund("NEW1", first_seen_date="2026-12-08", estab_date="2026-01-05")
        self._nav("NEW1", "2026-12-07")
        self.conn.commit()
        day1 = runcontext.build(self.conn, self.cfg, "r1", "2026-12-08", ["bond"])
        self.assertEqual(day1["universe"], 9)
        self.assertEqual(day1["by_reason"].get("discovered_today"), 1)
        self.assertEqual(day1["nav_as_of"], "2026-12-07")
        self.assertEqual(day1["coverage_pct"], 100.0)
        # day2：NEW1 不再是"今天才发现"，纳入池子，覆盖率仍 100%
        self._nav("NEW1", "2026-12-08")
        for i in range(9):
            self._nav("OLD%02d" % i, "2026-12-08")
        self.conn.commit()
        day2 = runcontext.build(self.conn, self.cfg, "r2", "2026-12-09", ["bond"])
        self.assertEqual(day2["universe"], 10)
        self.assertEqual(day2["by_reason"].get("included"), 10)
        self.assertEqual(day2["nav_as_of"], "2026-12-08")

    def test_coverage_denominator_is_pool_not_fund_table(self):
        for i in range(10):
            self._fund("F%02d" % i)
            if i < 8:
                self._nav("F%02d" % i, "2026-12-04")
                self._nav("F%02d" % i, "2026-12-07")
        # 池外基金（清盘）有净值，不得抬高覆盖率
        self._fund("DEAD", fund_status="liquidated")
        self._nav("DEAD", "2026-12-07")
        # 池内 2 只 12-04 没净值 → 12-07 覆盖 8/10=80% < 90%，有效日退到 12-04
        self._nav("F08", "2026-12-04")
        self._nav("F09", "2026-12-04")
        self.conn.commit()
        cov = runcontext.coverage(self.conn, ["F%02d" % i for i in range(10)], "2026-12-08")
        by_date = {r["date"]: r for r in cov["by_date"]}
        self.assertEqual(by_date["2026-12-07"]["funds"], 8)
        self.assertEqual(by_date["2026-12-07"]["coverage_pct"], 80.0)
        ctx = runcontext.build(self.conn, self.cfg, "r3", "2026-12-08", ["bond"])
        # Stage 6.12 / F-78：12-07 只有 80%，双门禁不合格 → 本轮没有可发布的有效日。
        # 旧行为会退到 12-04（当天 100%，但没有任何与 12-04 同日的冻结证据），
        # 等于用别的一天证明今天合格；现在只记录历史读数，不再赋予有效日。
        self.assertIsNone(ctx["nav_as_of"])
        self.assertIsNone(ctx["coverage_pct"])
        self.assertFalse(ctx["coverage_policy"]["qualified"])
        self.assertIn("coverage_evidence", ctx)

    def test_build_freezes_context_row(self):
        self._fund("A")
        self._nav("A", "2026-12-07")
        self.conn.commit()
        ctx = runcontext.build(self.conn, self.cfg, "run-1", "2026-12-08", ["bond"])
        saved = runcontext.load(self.conn, "2026-12-08")
        self.assertEqual(saved["run_id"], "run-1")
        self.assertEqual(saved["nav_as_of"], "2026-12-07")
        self.assertEqual(saved["universe_size"], 1)
        self.assertEqual(saved["universe_hash"], ctx["universe_hash"])
        self.assertIsNone(saved["metric_as_of"])
        runcontext.record_metric_as_of(self.conn, "2026-12-08", "2026-12-07")
        self.assertEqual(runcontext.load(self.conn, "2026-12-08")["metric_as_of"], "2026-12-07")

    def test_screen_run_link_is_how_gate_finds_context(self):
        """发布门禁只有 screen 的 run_id，必须能按它找回快照。

        run_context 主键是 nav_date（12-07），daily 的 run_id 与 screen 的 run_id
        又是两个不同的 id；三个 id 不通，门禁就只能静默重算 freshness，
        于是同轮里 screen 记 12-07、gate 算成 12-04（2026-12-08 的实际死法）。
        """
        self._fund("A")
        self._nav("A", "2026-12-07")
        self.conn.commit()
        runcontext.build(self.conn, self.cfg, "daily-1", "2026-12-07", ["bond"])
        self.assertIsNone(runcontext.load_by_run(self.conn, "screen-1"))
        runcontext.link_screen_run(self.conn, "2026-12-07", "screen-1")
        ctx = runcontext.load_by_run(self.conn, "screen-1")
        self.assertIsNotNone(ctx)
        self.assertEqual(ctx["business_date"], "2026-12-07")
        self.assertEqual(ctx["nav_as_of"], "2026-12-07")
        # daily 的 run_id 仍然能查到同一条（两个 id 指向同一轮）
        self.assertEqual(runcontext.load_by_run(self.conn, "daily-1")["business_date"],
                         "2026-12-07")

    def test_scope_codes_roundtrip(self):
        self._fund("A")
        self._fund("B", fund_status="liquidated")
        self._nav("A", "2026-12-07")
        self.conn.commit()
        runcontext.build_scope(self.conn, self.cfg, "2026-12-08", ["bond"])
        self.assertEqual(runcontext.scope_codes(self.conn, "2026-12-08"), ["A"])
        self.assertEqual(runcontext.scope_codes(self.conn, "2026-12-09"), [])

    def test_universe_hash_changes_with_pool(self):
        self._fund("A")
        self._nav("A", "2026-12-07")
        self.conn.commit()
        h1 = runcontext.build_scope(self.conn, self.cfg, "2026-12-08", ["bond"])["universe_hash"]
        self._fund("B", first_seen_date="2026-12-08")
        self._nav("B", "2026-12-07")
        self.conn.commit()
        h2 = runcontext.build_scope(self.conn, self.cfg, "2026-12-08", ["bond"])["universe_hash"]
        self.assertEqual(h1, h2)  # 当天新发现不进池 → 哈希不变
        h3 = runcontext.build_scope(self.conn, self.cfg, "2026-12-09", ["bond"])["universe_hash"]
        self.assertNotEqual(h1, h3)


if __name__ == "__main__":
    unittest.main()
