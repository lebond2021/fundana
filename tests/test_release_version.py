"""版本一致性：镜像标签、Git tag、运行期 code_version、README 与 CHANGELOG 必须同源（F-87）。

多个版本源各写一份是"看起来对、实际漂移"的典型：镜像标 1.0.x，而 /api/v1/healthz
长期返回 0.1.0。这里把每个可见位置都读回来比对，任何一处漏改都会失败。
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

import fundana

ROOT = Path(__file__).resolve().parent.parent
SEMVER = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.]+)?$")


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


class ReleaseVersionTest(unittest.TestCase):
    def test_version_is_semver(self) -> None:
        self.assertRegex(fundana.__version__, SEMVER)

    def test_app_yaml_matches_package(self) -> None:
        text = _read("config/app.yaml")
        match = re.search(r'^\s*code_version:\s*"([^"]+)"', text, re.M)
        self.assertIsNotNone(match, "config/app.yaml 缺少 code_version")
        self.assertEqual(match.group(1), fundana.__version__)

    def test_dockerfile_build_version_matches(self) -> None:
        text = _read("deploy/docker/Dockerfile")
        match = re.search(r"^ARG BUILD_VERSION=(\S+)", text, re.M)
        self.assertIsNotNone(match, "Dockerfile 缺少 ARG BUILD_VERSION")
        self.assertEqual(match.group(1), fundana.__version__)

    def test_readme_badge_matches(self) -> None:
        text = _read("README.md")
        versions = set(re.findall(r"fundana%3A(\d+\.\d+\.\d+)", text))
        self.assertTrue(versions, "README 没有镜像版本徽章")
        self.assertEqual(versions, {fundana.__version__}, "README 徽章与包版本不一致")

    def test_changelog_top_version_matches(self) -> None:
        text = _read("CHANGELOG.md")
        headings = re.findall(r"^## \[([0-9]+\.[0-9]+\.[0-9]+)\]", text, re.M)
        self.assertTrue(headings, "CHANGELOG 没有版本小节")
        self.assertEqual(headings[0], fundana.__version__)
        self.assertNotIn("## [Unreleased]\n\n### Added\n- `GET /api/v1/meta/datasets`", text)

    def test_no_stale_zero_version_in_config(self) -> None:
        for relative in ("config/app.yaml", "fundana/__init__.py"):
            self.assertNotIn('"0.1.0"', _read(relative), relative + " 还留着 0.1.0")


if __name__ == "__main__":
    unittest.main()
