"""Stage 6.14 §8/§13：覆盖门禁拦下的轮次必须记 controlled_skip，不能记 failed。

2026-12-11 21:30 的窗口采集已完成，但 due 95.77% < 97%，runcontext 清空 nav_as_of，
daily 落进 not as_of 分支后被记成 failed —— 连续失败窗口与自然窗口验收因此失真。
"""
from __future__ import annotations

import inspect
import unittest

from fundana import daily


class PolicyBlockOutcomeTest(unittest.TestCase):
    def test_no_block_returns_none(self):
        self.assertIsNone(daily.policy_block_outcome({"blocked_by": []}))
        self.assertIsNone(daily.policy_block_outcome({}))
        self.assertIsNone(daily.policy_block_outcome(None))

    def test_policy_block_is_controlled_skip(self):
        out = daily.policy_block_outcome({
            "blocked_by": ["due_coverage_below_97"],
            "policy_blocked_by": ["due_coverage_below_97"],
            "legacy_qualified": True, "policy_qualified": False})
        self.assertEqual(out["status"], "controlled_skip")
        self.assertEqual(out["reason"], "coverage_below_publish_threshold")
        self.assertEqual(out["blocked_by"], ["due_coverage_below_97"])
        self.assertFalse(out["policy_qualified"])
        self.assertTrue(out["legacy_qualified"])

    def test_legacy_only_block_is_also_controlled_skip(self):
        out = daily.policy_block_outcome({
            "blocked_by": ["legacy_coverage_below_90"],
            "policy_blocked_by": [], "legacy_qualified": False,
            "policy_qualified": True})
        self.assertEqual(out["status"], "controlled_skip")
        self.assertEqual(out["policy_blocked_by"], [])

    def test_failed_path_only_after_block_check(self):
        src = inspect.getsource(daily)
        i_block = src.index("policy_block_outcome(_gate)")
        i_failed = src.index('"no_effective_nav_date"')
        self.assertLess(i_block, i_failed, "门禁拦截必须先于 failed 分支")


if __name__ == "__main__":
    unittest.main()
