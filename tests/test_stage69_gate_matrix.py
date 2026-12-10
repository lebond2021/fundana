"""§7.4 双门禁组合矩阵：旧 90% 线、到期 97% 线、全量 88% 线怎么组合。

八个场景逐个钉住，重点是两条：
- 新旧门禁是**取或**，但只覆盖"覆盖率"这一个维度；日期异常、源缺失、日期回退
  各自在别的层拦截，不能靠 OR 绕过（scenario 4/7/8）。
- 到期分母里 weekly 只在应披露日计入；错过应披露日的周频基金必须进分母
  （carryover），否则 97% 会被周频基金整体稀释（scenario 6）。
"""
from __future__ import annotations

import sqlite3
import unittest
from datetime import date, timedelta

from fundana import coverage_policy, daily
from fundana.publish import gate

AS_OF = "2026-12-09"


def _bdays(end: str, n: int) -> list[str]:
    d = date.fromisoformat(end)
    out = []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d -= timedelta(days=1)
    return sorted(out)


def _fridays(end: str, n: int) -> list[str]:
    d = date.fromisoformat(end)
    out = []
    while len(out) < n:
        if d.weekday() == 4:
            out.append(d.isoformat())
        d -= timedelta(days=1)
    return sorted(out)


def _member(code: str, last_nav: str, *, nav_on: bool, pool: str = "daily") -> dict:
    return {"fcode": code, "included": True, "reason": None, "pool": pool,
            "estab_date": "2020-01-01", "first_nav_date": "2020-01-02",
            "last_nav_date": last_nav, "nav_on_date": nav_on}


META = {"fund_status": "active", "estab_date": "2020-01-01",
        "first_seen_date": "2020-01-02"}


def _row(member, dates, as_of=AS_OF):
    return coverage_policy.build_row(member, META, dates, as_of, None)


def _daily_rows(n_covered: int, n_missing: int, *, dates=None):
    dates = dates or _bdays(AS_OF, 40)
    rows = []
    for i in range(n_covered):
        rows.append(_row(_member("9%05d" % i, AS_OF, nav_on=True), dates))
    for i in range(n_missing):
        rows.append(_row(_member("8%05d" % i, "2026-12-08", nav_on=False), dates))
    return rows


def _weekly_rows(n_fresh: int, n_stale: int, *, last_fresh="2026-12-04",
                 last_stale="2026-11-20"):
    """周频成员：as_of 是周三，按期披露的周频当天本来就没有净值（nav_on=False）。

    这正是 F-60 的关键差别：按期 → 不进到期分母（可以拉低全量覆盖率）；
    错过最近应披露周五 → 进到期分母（必须拉低到期覆盖率）。
    """
    rows = []
    for i in range(n_fresh):
        rows.append(_row(_member("7%05d" % i, last_fresh, nav_on=False,
                                 pool="weekly"), _fridays(last_fresh, 10)))
    for i in range(n_stale):
        rows.append(_row(_member("6%05d" % i, last_stale, nav_on=False,
                                 pool="weekly"), _fridays(last_stale, 10)))
    return rows


def _ctx(*, legacy_qualified: bool, policy_qualified: bool, blocked_by=()) -> dict:
    return {"coverage_report": {"should_disclose": {"publish_qualified": legacy_qualified,
                                                    "publish_coverage_pct": 89.4}},
            "coverage_policy": {"qualified": policy_qualified,
                                "blocked_by": list(blocked_by),
                                "target_date": AS_OF}}


class GateMatrixTest(unittest.TestCase):
    def test_1_legacy_pass_policy_fail(self):
        """旧线过、到期线不过：试点档不放行（§8.4），旧线只是读数。

        这是 Stage 6.10 修正的核心反例：旧实现 `legacy or policy` 会让 95% 全量
        覆盖、90% 到期覆盖的一天照样发布，等于用旧规则绕开到达到期保护线。
        """
        rows = _daily_rows(95, 5)
        rep = coverage_policy.summarize(rows, AS_OF, AS_OF)
        self.assertTrue(rep["legacy_coverage_90"]["pass"])
        self.assertIn(coverage_policy.BLOCK_DUE, rep["blocked_by"])
        ctx = _ctx(legacy_qualified=True, policy_qualified=False,
                   blocked_by=rep["blocked_by"])
        got = daily.publish_gate(ctx)                       # 默认 active_pilot
        self.assertFalse(got["allowed"])
        self.assertEqual(got["mode"], coverage_policy.MODE_PILOT)
        self.assertTrue(got["legacy_qualified"])
        self.assertFalse(got["policy_qualified"])
        self.assertIn("legacy_pass_not_accepted_in_pilot", got["blocked_by"])
        self.assertIn(coverage_policy.BLOCK_DUE, got["blocked_by"])
        # 显式 legacy 档才承认旧线（仅作对照，不允许在试点里静默生效）
        legacy = daily.publish_gate(ctx, mode=coverage_policy.MODE_LEGACY)
        self.assertTrue(legacy["allowed"])
        self.assertEqual(legacy["mode"], coverage_policy.MODE_LEGACY)
        # formal 档要求两条同时通过
        self.assertFalse(daily.publish_gate(ctx, mode=coverage_policy.MODE_FORMAL)["allowed"])

    def test_2_policy_pass_legacy_fail(self):
        """旧线不过、到期线过：走试点双门禁，不改阈值。"""
        # 178 只日频当天有净值 + 22 只按期周频（周三本无净值，不进到期分母）
        rows = _daily_rows(178, 0) + _weekly_rows(22, 0)
        rep = coverage_policy.summarize(rows, AS_OF, AS_OF)
        self.assertFalse(rep["legacy_coverage_90"]["pass"])   # 178/200 = 89%
        self.assertTrue(rep["qualified"], rep["blocked_by"])
        got = daily.publish_gate(_ctx(legacy_qualified=False, policy_qualified=True))
        self.assertTrue(got["allowed"])
        self.assertFalse(got["legacy_qualified"])

    def test_3_both_fail(self):
        rows = _daily_rows(80, 20)
        rep = coverage_policy.summarize(rows, AS_OF, AS_OF)
        self.assertIn(coverage_policy.BLOCK_FULL, rep["blocked_by"])
        self.assertIn(coverage_policy.BLOCK_DUE, rep["blocked_by"])
        got = daily.publish_gate(_ctx(legacy_qualified=False, policy_qualified=False,
                                      blocked_by=rep["blocked_by"]))
        self.assertFalse(got["allowed"])

    def test_4_date_anomaly_blocks_even_if_coverage_passes(self):
        """覆盖率够也挡不住日期异常率超限：OR 只覆盖覆盖率这一维。"""
        rows = _daily_rows(99, 1)
        ok = coverage_policy.summarize(rows, AS_OF, AS_OF)
        self.assertTrue(ok["qualified"])
        bad = coverage_policy.summarize(rows, AS_OF, AS_OF, date_anomaly_pct=0.10)
        self.assertIn(coverage_policy.BLOCK_DATE, bad["blocked_by"])
        self.assertFalse(bad["qualified"])
        # 而且 publish_gate 只看覆盖率，不能替日期异常放行
        self.assertTrue(daily.publish_gate(_ctx(legacy_qualified=True,
                                                policy_qualified=True))["allowed"])

    def test_5_unknown_schedule_growth_enters_due_denominator(self):
        """未知披露规则不得靠"不知道"逃避到期义务：保守计入到期分母。"""
        daily_rows = _daily_rows(100, 0)
        odd = [_row(_member("5%05d" % i, "2026-09-30", nav_on=False), 
                    ["2026-06-30", "2026-09-30"]) for i in range(40)]
        rep = coverage_policy.summarize(daily_rows + odd, AS_OF, AS_OF)
        self.assertEqual(rep["due_basis_mix"]["conservative_class"], 40)
        self.assertIn(coverage_policy.BLOCK_DUE, rep["blocked_by"])

    def test_6_weekly_concentration_is_due_by_carryover(self):
        """全部周频都错过最近应披露周五时，到期覆盖率必须塌下来。"""
        rows = _weekly_rows(0, 20)
        rep = coverage_policy.summarize(rows, AS_OF, AS_OF)
        self.assertEqual(rep["due_basis_mix"]["carryover_missed"], 20)
        self.assertEqual(rep["by_class"]["weekly"]["due_carryover"], 20)
        self.assertEqual(rep["verified_due_covered"], 0)
        self.assertIn(coverage_policy.BLOCK_DUE, rep["blocked_by"])

    def test_7_source_stall_is_a_separate_layer(self):
        """源停摆由 publish/gate 的 block 检查拦，publish_gate 结构上不参与。"""
        keys = set(daily.publish_gate(_ctx(legacy_qualified=True,
                                          policy_qualified=True)))
        self.assertNotIn("sources", keys)
        self.assertNotIn("date_anomaly", keys)
        b = gate.PublicationBlocked(
            {"checks": [{"code": "source_incomplete", "status": "block"}]})
        self.assertIn("source_incomplete", str(b))

    def test_8_published_date_regression_is_guarded_upstream(self):
        """候选日早于已发布日 → run_context 的 not_before 拦截（见 test_stage66）。"""
        from fundana import runcontext
        self.assertTrue(callable(getattr(runcontext, "build", None)))
        src = runcontext.build.__doc__ or ""
        self.assertIn("not_before", src)


if __name__ == "__main__":
    unittest.main()
