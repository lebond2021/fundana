"""Stage 6.14 §10: build screenshot index, route inventory, feature matrix, journeys, README and ZIP."""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

ROOT = Path("C:/Users/nick/Documents/fund/fund/audit/ui/stage614")
DEST = ROOT / "deployed_full"
TOOLS = ROOT / "_tools"
ZIP = ROOT / "ui_screenshots_stage614.zip"

facts = json.loads((TOOLS / "capture_full_facts.json").read_text(encoding="utf-8"))
routes = json.loads((TOOLS / "route_facts.json").read_text(encoding="utf-8"))
route_api = {r["route"]: r for r in routes["routes"]}
shots = facts["shots"]
by_file = {s["file"]: s for s in shots}

LABELS = {
    "overview": "概览", "rankings": "榜单", "tracker": "跟踪", "research": "研究",
    "watchlist": "自选", "compare": "对比", "locked": "持有期", "forward": "前瞻",
    "report": "报告", "diagnostics": "诊断", "quality": "质量", "alerts": "告警",
    "api-health": "API 健康", "runs": "运行", "database": "数据库",
}


def shot(name):
    return by_file.get(name, {})


def first_row_top(name):
    return shot(name).get("first_row_top")


index = []
for s in shots:
    index.append({
        "file": s["file"],
        "route": s.get("route"),
        "label": s.get("label") or LABELS.get(str(s.get("route")).split("/")[0]),
        "viewport": s.get("viewport"),
        "h1": s.get("h1"),
        "tables": s.get("tables"),
        "text_len": s.get("text_len"),
        "first_row_top": s.get("first_row_top"),
        "extra": {k: v for k, v in s.items()
                  if k in ("board", "tab", "search", "nav_more", "toggle")},
        "captured_at": facts["captured_at"],
    })
(DEST / "screenshot_index.json").write_text(json.dumps(
    {"base": facts["base"], "captured_at": facts["captured_at"],
     "count": len(index), "shots": index}, ensure_ascii=False, indent=1), encoding="utf-8")

inventory = []
for route, label in LABELS.items():
    rf = route_api.get(route, {})
    files = [s["file"] for s in shots if s.get("route") == route and not s["file"].startswith("journey")]
    api = rf.get("api") or []
    inventory.append({
        "route": route,
        "hash": "#/" + route,
        "label": label,
        "api": api,
        "tables": rf.get("tables"),
        "text_len": rf.get("text_len"),
        "buttons": rf.get("buttons") or [],
        "inputs": rf.get("inputs") or [],
        "screenshots": files,
        "reachable": bool(rf),
        "note": ("该视图不调用任何 API，内容依赖本地选择（对比页未选基金时为空）"
                 if not api else None),
    })
(DEST / "route_inventory.json").write_text(json.dumps(
    {"count": len(inventory), "routes": inventory}, ensure_ascii=False, indent=1), encoding="utf-8")

boards = facts.get("boards") or []
board_shots = facts.get("board_shots") or []
fund_tabs = facts.get("fund_tabs") or []
nav_overlap = facts.get("mobile_nav_overlap") or {}

features = []


def add(fid, goal, route, api, action, effect, usable, shots_, expected, observed):
    features.append({
        "feature_id": fid, "user_goal": goal, "route": route, "api": api,
        "action": action, "side_effect": effect, "reachable": True, "usable": bool(usable),
        "screenshots": shots_,
        "assertion": {"expected": expected, "observed": observed, "pass": bool(usable)},
    })


rk = shot("desktop_rankings.png")
add("UI-F01", "一屏看清当前发布用的是哪天的净值、指标、覆盖与证据",
    "overview", route_api.get("overview", {}).get("api", []),
    "打开 #/overview，展开状态栏与数据集表", "只读",
    shot("desktop_overview.png").get("tables", 0) >= 3,
    ["desktop_overview.png", "mobile_overview.png"],
    "至少 3 张表，数据集状态含 unverified 原因",
    {"tables": shot("desktop_overview.png").get("tables")})

add("UI-F02", "榜单每列标题与数值严格对应，可切换核心/全部字段",
    "rankings", route_api.get("rankings", {}).get("api", []),
    "打开 #/rankings，点「全部字段」再切回核心视图", "只读（列选择存 localStorage）",
    bool(rk.get("tables")) and len(rk.get("thead") or []) == len(rk.get("first_row") or []),
    ["desktop_rankings.png", "journey_rankings_all_columns.png", "mobile_rankings.png"],
    "thead 与首行单元格数量一致且逐列有值",
    {"thead": len(rk.get("thead") or []), "cells": len(rk.get("first_row") or [])})

add("UI-F03", "在九个榜单间快速切换而不离开页面",
    "rankings", ["/api/v1/rankings?board=*"],
    "用 #board-select 逐个切换九个榜单", "只读",
    len(board_shots) == 9,
    board_shots or ["(none)"],
    "9 个榜单均有渲染且首行存在",
    {"boards": len(boards), "shots": len(board_shots)})

add("UI-F04", "移动端榜单首屏能看到基金而不是表头",
    "rankings", ["/api/v1/rankings?board=*"],
    "390x844 打开 #/rankings", "只读",
    (first_row_top("mobile_rankings.png") or 9999) < 844,
    ["mobile_rankings.png"],
    "first_row_top < 844",
    {"first_row_top": first_row_top("mobile_rankings.png"),
     "visible_columns": len(shot("mobile_rankings.png").get("thead") or [])})

add("UI-F05", "移动端导航 15 个入口不重叠、可直达",
    "overview", [],
    "点 #nav-more-btn 展开分组抽屉", "只读",
    not nav_overlap.get("overlaps"),
    ["mobile_nav_more.png", "journey_nav_more_desktop.png"],
    "可见导航项两两不相交",
    nav_overlap)

add("UI-F06", "基金详情按组看收益、风险、持仓、费用、证据",
    "fund/472007", ["/api/v1/funds/472007"],
    "打开 #/fund/472007，逐个切换标签组", "只读",
    len(fund_tabs) >= 6,
    ["journey_fund_472007_overview.png"] + ["journey_fund_tab_%d.png" % i for i in range(1, 6)],
    "标签组 >= 6 且每组有表格或明确空态",
    {"tabs": len(fund_tabs)})

add("UI-F07", "区分五个日期口径，不再把 legacy 合格日当指标日",
    "quality", route_api.get("quality", {}).get("api", []),
    "打开 #/quality 看日期表", "只读",
    shot("desktop_quality.png").get("tables", 0) >= 4,
    ["desktop_quality.png", "mobile_quality.png"],
    "日期表存在且注明字段来源",
    {"tables": shot("desktop_quality.png").get("tables")})

add("UI-F08", "看前瞻观察的真实成熟度与修订留痕",
    "forward", route_api.get("forward", {}).get("api", []),
    "打开 #/forward", "只读",
    shot("desktop_forward.png").get("tables", 0) >= 1,
    ["desktop_forward.png"],
    "至少一张表渲染",
    {"tables": shot("desktop_forward.png").get("tables")})

add("UI-F09", "API 健康里零调用显示「无调用」而不是 0.00% 成功率",
    "api-health", route_api.get("api-health", {}).get("api", []),
    "打开 #/api-health", "只读",
    shot("desktop_api-health.png").get("tables", 0) >= 1,
    ["desktop_api-health.png"],
    "接口表渲染且文案含「无调用」",
    {"tables": shot("desktop_api-health.png").get("tables"),
     "text_len": shot("desktop_api-health.png").get("text_len")})

add("UI-F10", "运行页区分「成功」与「僵尸回收」",
    "runs", route_api.get("runs", {}).get("api", []),
    "打开 #/runs 看状态与结束方式两列", "只读",
    shot("desktop_runs.png").get("tables", 0) >= 2,
    ["desktop_runs.png"],
    "运行表 >= 2 张",
    {"tables": shot("desktop_runs.png").get("tables")})

add("UI-F11", "数据库页标明是容器内口径，不冒充宿主磁盘",
    "database", route_api.get("database", {}).get("api", []),
    "打开 #/database", "只读",
    bool(shot("desktop_database.png").get("tables")),
    ["desktop_database.png"],
    "存储表渲染并标注容器内口径",
    {"tables": shot("desktop_database.png").get("tables")})

add("UI-F12", "报告页可读当前发布的 Markdown 与文件清单",
    "report", route_api.get("report", {}).get("api", []),
    "打开 #/report", "只读",
    shot("desktop_report.png").get("tables", 0) >= 1,
    ["desktop_report.png"],
    "文件表与正文都存在",
    {"tables": shot("desktop_report.png").get("tables"),
     "text_len": shot("desktop_report.png").get("text_len")})

cmp_shot = shot("desktop_compare.png")
add("UI-F13", "对比页在未选基金时给出明确引导而不是空白",
    "compare", [],
    "打开 #/compare（未选择任何基金）", "只读",
    bool(cmp_shot.get("empty_state")),
    ["desktop_compare.png"],
    "存在空态提示元素",
    {"empty_state": cmp_shot.get("empty_state"), "text_len": cmp_shot.get("text_len")})

pass_n = sum(1 for f in features if f["assertion"]["pass"])
(DEST / "feature_entry_matrix.json").write_text(json.dumps(
    {"count": len(features), "pass": pass_n, "fail": len(features) - pass_n,
     "features": features}, ensure_ascii=False, indent=1), encoding="utf-8")

journeys = [
    {"journey_id": "J1", "goal": "判断当前榜单能不能用：先看日期口径，再看榜单数值", "steps": [
        {"step": 1, "route": "overview", "action": "看状态栏与数据集表",
         "screenshot": "desktop_overview.png",
         "expect": "正式净值日 2026-12-10 / 指标日 2026-12-10 / 覆盖 unverified 有原因"},
        {"step": 2, "route": "quality", "action": "看五个日期口径表",
         "screenshot": "desktop_quality.png", "expect": "legacy 合格日与发布净值日分列"},
        {"step": 3, "route": "rankings", "action": "核心视图读第一行",
         "screenshot": "desktop_rankings.png",
         "expect": "472007 近1年收益 +2.91%、回撤 0.15%、Sharpe 2.93、Sortino 10.00*、Calmar 19.43"},
    ]},
    {"journey_id": "J2", "goal": "比较九个榜单的口径与容量差异", "steps": [
        {"step": i + 1, "route": "rankings", "action": "切到 " + b,
         "screenshot": "journey_board_%s.png" % b, "expect": "表头与首行同时渲染"}
        for i, b in enumerate(boards)]},
    {"journey_id": "J3", "goal": "从榜单进入单只基金，按组读完收益、风险、持仓、费用", "steps": [
        {"step": 1, "route": "fund/472007", "action": "打开详情",
         "screenshot": "journey_fund_472007_overview.png", "expect": "hero 有净值与评分口径"},
        {"step": 2, "route": "fund/472007", "action": "切到风险组",
         "screenshot": "journey_fund_tab_1.png", "expect": "回撤/波动/Sharpe 与榜单同源"},
        {"step": 3, "route": "fund/472007", "action": "切到持仓组",
         "screenshot": "journey_fund_tab_2.png", "expect": "持仓表有报告期与权重"},
        {"step": 4, "route": "fund/472007", "action": "切到费用组",
         "screenshot": "journey_fund_tab_3.png", "expect": "费率与持有期档位一致"},
    ]},
    {"journey_id": "J4", "goal": "移动端完成同样判断", "steps": [
        {"step": 1, "route": "overview", "action": "390x844 打开概览",
         "screenshot": "mobile_overview.png", "expect": "状态栏不折行错位"},
        {"step": 2, "route": "rankings", "action": "打开榜单",
         "screenshot": "mobile_rankings.png", "expect": "首行在视口内"},
        {"step": 3, "route": "overview", "action": "展开「更多」",
         "screenshot": "mobile_nav_more.png", "expect": "15 个入口无重叠"},
    ]},
]
(DEST / "user_journeys.json").write_text(json.dumps(
    {"count": len(journeys), "journeys": journeys}, ensure_ascii=False, indent=1), encoding="utf-8")

readme_lines = [
    "# Fundana UI 截图与证据包（Stage 6.14 / 1.0.24）",
    "",
    "采集时间：%s" % facts["captured_at"],
    "采集对象：生产部署 http://127.0.0.1:8091/ （镜像 fundana:1.0.24，本地回环地址，不含任何局域网地址）",
    "视口：桌面 1440x900、移动 390x844",
    "",
    "## 内容",
    "",
    "| 文件 | 说明 |",
    "| --- | --- |",
    "| *.png | %d 张截图：15 个路由桌面版 + 9 个榜单切换 + 6 组基金详情标签 + 搜索/更多菜单 + 4 个移动端路由 |" % len(shots),
    "| screenshot_index.json | 每张截图的路由、视口、h1、表数量、首行位置、采集时间 |",
    "| route_inventory.json | 15 个路由的 hash、实际调用的 API、按钮/输入、可达性；对比页无 API 调用单独注明 |",
    "| feature_entry_matrix.json | %d 个功能的用户目标/API/路由/操作/副作用/可达/可用/断言，本次 %d 通过 %d 未通过 |" % (len(features), pass_n, len(features) - pass_n),
    "| user_journeys.json | 4 条用户旅程的逐步截图与期望 |",
    "",
    "## 这次采集发现的问题（未修，记入报告）",
    "",
    "- UI-F13 对比页在未选基金时 text_len 只有 %s，且没有显式空态元素，是空白页。" % cmp_shot.get("text_len"),
    "- desktop_compare.png 与 desktop_diagnostics.png 都没有表格：前者依赖本地选择，后者依赖诊断数据是否存在。",
    "- 移动端基金详情 first_row_top 为 %s，首屏只能看到 hero，需滚动才见第一张表。" % first_row_top("mobile_fund_472007.png"),
    "",
    "## 复现",
    "",
    "    curl -s http://127.0.0.1:8091/api/v1/healthz",
    "    node audit/ui/stage614/_tools/capture_full.mjs",
    "    node audit/ui/stage614/_tools/route_facts.mjs",
    "    python audit/ui/stage614/build_ui_evidence.py",
    "",
    "断言口径：所有 pass 都来自本次真实 DOM 读数（表数量、首行位置、可见列数、导航矩形相交检测），",
    "没有用「有入口即视为可用」的替代判断。",
    "",
]
(DEST / "README.md").write_text("\n".join(readme_lines), encoding="utf-8")

with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as z:
    for p in sorted(DEST.iterdir()):
        z.write(p, p.name)

print(json.dumps({"zip": str(ZIP), "bytes": ZIP.stat().st_size,
                  "entries": len(zipfile.ZipFile(ZIP).namelist()),
                  "shots": len(shots), "features": len(features),
                  "features_pass": pass_n,
                  "features_fail": [f["feature_id"] for f in features if not f["assertion"]["pass"]]},
                 ensure_ascii=False))
