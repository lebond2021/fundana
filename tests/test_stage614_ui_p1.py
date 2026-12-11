"""Stage 6.14 §9.3–§9.6 前端 P1：移动导航 / 榜单首屏 / 概览卡片 / 基金详情 / 状态语义 / 可访问性。

全部是静态断言：直接读 web/app.js、web/index.html、web/styles.css 源码，不启浏览器、
不发请求、不依赖数据库。目的是锁住六个容易回退的结构事实：

1. 移动端核心列必须从 RANK_CORE_KEYS 派生（不能另写一份列名清单）；
2. 导航收敛成 5 个任务入口后，15 条 hash 路由一条都不能少；
3. 概览 hero 的 run_id/generation 降级、右侧必须有信息；
4. 基金详情 10 个页签收敛为 6 组，旧 ?tab= 深链仍可用；
5. 五个日期分开标注、零调用显示「无调用」、容器口径写明；
6. 新增控件都有 aria、无任何外部依赖、无硬编码局域网地址。

首屏实测（2026-12-11，headless Chrome + 本地 stub 接口，390×844 DPR2，
路由 #/rankings）：表格首行 getBoundingClientRect().top = 389px，
落在 844px 视口的上半部（< 422）；同一页面可见列 7 列、页面无横向溢出
（document.scrollWidth = 390）。改动 CSS 压缩规则时请重跑该探针。
"""
from __future__ import annotations

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
APP = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
INDEX = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
CSS = (ROOT / "web" / "styles.css").read_text(encoding="utf-8")

# index.html 里必须保留的全部一级视图（与 route()/VIEWS 一一对应）
ALL_VIEWS = {
    "overview", "rankings", "tracker", "watchlist", "compare", "locked",
    "research", "forward", "report", "diagnostics", "quality", "alerts",
    "api-health", "runs", "database",
}


def _block(start_marker: str, end_marker: str = "\n}\n", src: str = APP) -> str:
    start = src.index(start_marker)
    return src[start:src.index(end_marker, start)]


def _core_keys() -> list[str]:
    m = re.search(r"var RANK_CORE_KEYS = \[(.*?)\];", APP, re.S)
    assert m, "RANK_CORE_KEYS 未定义"
    return re.findall(r'"([a-z0-9_]+)"', m.group(1))


class MobileRankColumnsTest(unittest.TestCase):
    def test_mobile_core_count_is_7_to_9(self):
        m = re.search(r"var RANK_MOBILE_CORE_N = (\d+);", APP)
        self.assertIsNotNone(m, "RANK_MOBILE_CORE_N 未定义")
        n = int(m.group(1))
        self.assertTrue(7 <= n <= 9, "移动端核心列必须是 7–9 列，当前 %d" % n)

    def test_mobile_keys_derived_from_core_keys(self):
        self.assertIn("function rankMobileCoreKeys() { return RANK_CORE_KEYS.slice(0, RANK_MOBILE_CORE_N); }", APP)
        body = APP.split("function rankMobileCoreKeys()")[1].split("\n")[0]
        # 派生函数里不允许出现第二份列名清单
        self.assertEqual(re.findall(r'"[a-z0-9_]+"', body), [], "rankMobileCoreKeys 不得写死列名")

    def test_visible_columns_use_derived_keys_with_guard(self):
        body = _block("function rankVisibleColumns(")
        self.assertIn("rankMobileCoreKeys()", body)
        self.assertIn("ctx.narrow", body)
        self.assertIn("picked.length >= 7", body)
        self.assertIn("picked.length <= 9", body)

    def test_narrow_flag_comes_from_viewport(self):
        self.assertIn("narrow: isNarrowViewport()", _block("function rankColumnContext("))
        self.assertIn('matchMedia("(max-width: 760px)")', APP)

    def test_mobile_css_keeps_first_screen_compact(self):
        """390 宽下首行能进视口上半部，靠的是 ≤760px 那组压缩规则，不能被删掉。"""
        block = CSS[CSS.index("@media (max-width: 760px) {\n  .hero { padding: 14px"):]
        block = block[: block.index("\n}\n") + 3]
        for needle in (
            ".rank-picker { padding: 5px 7px;",
            ".rank-status { font-size: 11px;",
            ".rank-filters { margin-bottom: 4px;",
            "#main h1 { font-size: 17.5px;",
        ):
            self.assertIn(needle, block, "移动端首屏压缩规则缺失：%s" % needle)


class NavGroupingTest(unittest.TestCase):
    def test_more_menu_exists_with_aria(self):
        self.assertIn('id="nav-more-btn"', INDEX)
        self.assertIn('aria-expanded="false"', INDEX)
        self.assertIn('aria-controls="nav-more"', INDEX)
        self.assertIn('id="nav-more"', INDEX)
        self.assertIn("aria-label=\"更多视图", INDEX)

    def test_more_menu_has_grouped_sections(self):
        panel = INDEX[INDEX.index('id="nav-more"'):INDEX.index("</nav>")]
        self.assertGreaterEqual(panel.count('class="nav-group"'), 3, "「更多」里应至少分 3 组")
        for label in ("我的基金", "研究输出", "专业"):
            self.assertIn('aria-label="%s"' % label, panel)

    def test_all_fifteen_routes_preserved(self):
        views = set(re.findall(r'data-view="([a-z-]+)"', INDEX))
        self.assertEqual(views, ALL_VIEWS, "一级视图被删或改名：%s" % (ALL_VIEWS ^ views))
        for view in ALL_VIEWS:
            self.assertIn('href="#/%s"' % view, INDEX, "hash 路由 %s 丢失" % view)

    def test_every_view_registered_in_router(self):
        views_block = _block("const VIEWS = {", "};")
        for view in ALL_VIEWS - {"fund"}:
            key = '"%s":' % view if "-" in view else "%s:" % view
            self.assertIn(key, views_block, "VIEWS 里缺 %s" % view)

    def test_more_button_active_survives_close(self):
        """closeNavMore 只负责收起面板，不能顺手清掉 .active（否则路由切换后高亮丢失）。"""
        body = _block("function closeNavMore(")
        self.assertNotIn('classList.remove("active")', body)
        self.assertIn('classList.remove("open")', body)
        self.assertIn('classList.toggle("active", inMore)', _block("function syncNavMore("))

    def test_nav_helpers_and_desktop_inline(self):
        for fn in ("function toggleNavMore(", "function closeNavMore(", "function syncNavMore("):
            self.assertIn(fn, APP)
        self.assertIn("syncNavMore(state.view)", APP)
        self.assertRegex(CSS, r"\.nav-more-btn \{\s*display: none;", "桌面端「更多」按钮应隐藏")
        self.assertRegex(CSS, r"\.nav-more \{\s*display: flex;", "桌面端「更多」分组应内联展开")


class OverviewHeroTest(unittest.TestCase):
    def test_run_metadata_demoted(self):
        body = _block("async function renderOverview(")
        self.assertIn("hero-meta", body)
        self.assertIn("运行信息（run_id / generation）", body)
        # 主副标题（h1 与 p.sub）里不再出现 run_id / generation
        sub = body[body.index('<p class="sub">'):body.index("</p>", body.index('<p class="sub">'))]
        self.assertNotIn("run_id", sub)
        self.assertNotIn("generation", sub)
        self.assertIn("日期与覆盖以「发布冻结」为准", sub)

    def test_hero_side_filled(self):
        self.assertIn("overviewHeroSide(pub.data, statusCov, statusDs)", APP)
        side = _block("function overviewHeroSide(")
        self.assertIn('class="hero-side"', side)
        self.assertIn("aria-label=", side)
        self.assertIn("publication.nav_as_of", side)
        self.assertIn("publication.metric_as_of", side)
        self.assertIn("未提供", side)


class FundDetailTest(unittest.TestCase):
    def test_tabs_collapsed_to_six_groups(self):
        block = _block("const FUND_TABS = [", "\n];")
        groups = re.findall(r'\["([a-z]+)", "([^"]+)", \[([^\]]*)\]\]', block)
        self.assertEqual(len(groups), 6, groups)
        subs = []
        for _, _, inner in groups:
            subs += re.findall(r'"([a-z]+)"', inner)
        self.assertEqual(sorted(subs), sorted(["overview", "decision", "performance", "nav",
                                               "risk", "factors", "holdings", "fees",
                                               "managers", "profile"]))

    def test_old_tab_deeplinks_still_map(self):
        alias = _block("const FUND_TAB_ALIAS = {", "};")
        for old in ("nav", "factors", "fees", "profile"):
            self.assertIn('%s: "' % old, alias, "旧 ?tab=%s 未映射" % old)
        self.assertIn("state.fundTab = fundTabKey(state.fundTabParam);", APP)

    def test_tabs_have_aria_roles(self):
        self.assertIn('role="tablist"', APP)
        self.assertIn('role="tab"', APP)
        self.assertIn('role="tabpanel"', APP)
        self.assertIn('aria-selected=', APP)

    def test_hero_side_and_period_units(self):
        self.assertIn("fundHeroSide(d)", APP)
        self.assertIn("近一年累计（未年化）", APP)
        self.assertIn("区间累计（未年化）", APP)
        self.assertIn("年化（365 天外推）", APP)
        self.assertIn("两个数字都对", APP, "12.16% 与 0.22% 的口径差异必须解释")


class StatusSemanticsTest(unittest.TestCase):
    def test_five_dates_distinguished(self):
        body = _block("function qualityDatesTable(")
        for label in ("已发布净值日", "指标真实结束日", "最新原始净值日",
                      "active_pilot 合格日", "legacy 对照日"):
            self.assertIn(label, body, "缺日期口径：%s" % label)
        for src in ("publication.nav_as_of", "publication.metric_as_of",
                    "datasets → active_pilot.as_of", "/quality → nav.effective_date"):
            self.assertIn(src, body, "缺字段来源：%s" % src)
        self.assertIn("发布冻结", body)
        self.assertIn("未提供", body)

    def test_quality_page_uses_publication_not_legacy_card(self):
        body = _block("async function loadQuality(")
        self.assertIn('api("/publications/current")', body)
        self.assertIn("qualityDatesTable(nav, pub, qCov, qDs)", body)
        self.assertIn("publication.nav_as_of", body)
        self.assertNotIn('stat("净值有效日"', body, "卡片不得再直接展示 legacy effective_date")

    def test_zero_calls_show_no_call(self):
        self.assertGreaterEqual(APP.count("无调用"), 3)
        quality = _block("async function loadQuality(")
        self.assertIn("var noCall = !s.calls;", quality)
        self.assertIn("无调用", quality)
        health = _block("async function loadApiHealth(")
        self.assertIn("var noCall = !s.calls;", health)
        self.assertIn("无调用", health)
        # 成功率单元格必须走 rateCell 分支，不能再把 fmtNum(...) 直接拼进 <td>
        self.assertIn("var rateCell = noCall", quality)
        self.assertIn('"<td class=\'num\'>" + rateCell + "</td>"', quality)

    def test_database_marks_container_scope(self):
        body = _block("async function renderDatabase(")
        self.assertIn("容器内", body)
        self.assertIn("容器内口径", body)
        self.assertIn("docker system df", body)
        self.assertIn("宿主", body)

    def test_runs_separates_success_and_zombie(self):
        self.assertIn('abandoned: "zombie"', APP)
        self.assertIn('success: "good"', APP)
        self.assertIn("看门狗回收（心跳停止）", APP)
        self.assertIn("<th>结束方式</th>", APP)
        self.assertNotIn('r.status === "ok" ? "good"', APP, "「成功」不能再落进橙色 warn")


class AccessibilityAndDepsTest(unittest.TestCase):
    def test_new_controls_have_aria(self):
        self.assertIn('id="board-select" aria-label=', APP)
        self.assertIn('aria-pressed=', APP)
        self.assertIn('aria-label="区间累计收益（未年化）"', APP)
        self.assertIn('aria-label="年化收益（365 天外推）"', APP)
        self.assertIn('aria-label="按基金代码或名称筛选"', APP)
        self.assertIn('class="hero-side" aria-label=', APP)

    def test_no_external_dependencies(self):
        for name, src in (("index.html", INDEX), ("app.js", APP), ("styles.css", CSS)):
            for bad in ("cdn.", "unpkg", "jsdelivr", "googleapis", "npm install"):
                self.assertNotIn(bad, src, "%s 引用了外部依赖 %s" % (name, bad))
        self.assertIn('src="/app.js"', INDEX)
        self.assertIn('href="/styles.css"', INDEX)
        self.assertEqual(len(re.findall(r"<script", INDEX)), 1)
        self.assertEqual(len(re.findall(r"<link", INDEX)), 1)

    def test_no_hardcoded_lan_address(self):
        for name, src in (("index.html", INDEX), ("app.js", APP), ("styles.css", CSS)):
            self.assertNotIn("192.168.", src, "%s 写死了局域网地址" % name)
            self.assertNotIn("10.0.0.", src, "%s 写死了内网地址" % name)

    def test_api_contract_untouched(self):
        self.assertIn('const API = "/api/v1"', APP)
        self.assertNotIn("/api/v2", APP)
        self.assertNotIn("fetch(\"http", APP)


if __name__ == "__main__":
    unittest.main()
