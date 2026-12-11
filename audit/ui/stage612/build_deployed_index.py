# -*- coding: utf-8 -*-
"""生成 deployed_index.json：部署后（1.0.19）在真实生产 UI 上的截图清单。"""
import json, pathlib, datetime
ROOT = pathlib.Path(__file__).resolve().parent
DIR = ROOT / "deployed"
M = {
 "dep_overview_desktop": ["#/overview", "概览", "部署后首屏｜覆盖状态如实显示“正式净值日 2026-12-10 · 证据未就绪（无冻结覆盖证据）”", "desktop 1440x900", ["F-78", "UI-A"]],
 "dep_rankings_desktop": ["#/rankings", "榜单", "部署后首屏｜稳健榜 33 只，31 列首列固定", "desktop 1440x900", ["UI-F"]],
 "dep_fund_472007_desktop": ["#/fund/472007", "基金详情", "部署后首屏｜汇添富利率债", "desktop 1440x900", ["UI-ENTRY"]],
 "dep_fund_999999_desktop": ["#/fund/999999", "基金详情", "异常态｜不存在的代码给出空态说明与三个动作按钮", "desktop 1440x900", ["UI-D"]],
 "dep_research_desktop": ["#/research", "研究", "研究页｜正式增强榜 1 年窗口 11 只（不再写死 0）+ 398 只观察池", "desktop 1440x900", ["UI-B"]],
 "dep_tracker_desktop": ["#/tracker", "跟踪", "跟踪页｜口径说明按实际交易日累积，不再写死“1 个交易日”", "desktop 1440x900", ["UI-C"]],
 "dep_overview_mobile": ["#/overview", "概览", "移动首屏｜390 宽无横向溢出（scrollWidth=390，缩放 1）", "mobile 390x844", ["UI-E"]],
 "dep_rankings_mobile": ["#/rankings", "榜单", "移动首屏｜390 宽无横向溢出", "mobile 390x844", ["UI-E"]],
 "dep_fund_472007_mobile": ["#/fund/472007", "基金详情", "移动首屏｜390 宽无横向溢出", "mobile 390x844", ["UI-E"]],
 "dep_fund_999999_mobile": ["#/fund/999999", "基金详情", "移动空态｜390 宽", "mobile 390x844", ["UI-D", "UI-E"]],
}
def iso(d):
    return datetime.datetime.fromtimestamp(d).astimezone().isoformat(timespec="seconds")
items = []
for f in sorted(DIR.glob("*.png")):
    key = f.stem
    m = M.get(key)
    if not m:
        print("UNMAPPED", f.name); continue
    items.append({"screenshot_id": key, "relative_path": "audit/ui/stage612/deployed/" + f.name,
                  "route": m[0].split("?")[0], "page_name": m[1], "entry_path": m[0],
                  "scenario": m[2], "viewport": m[3], "capture_time": iso(f.stat().st_mtime),
                  "environment": "production docker fundana:1.0.19 http://127.0.0.1:8091",
                  "fixture_or_real": "real", "feature_ids": m[4],
                  "notes": "部署后实拍；覆盖状态来自 /api/v1/coverage/status（gen100 上下文建于 0064 之前，故为 unverified）"})
out = {"generated_at": iso(datetime.datetime.now().timestamp()), "base_url": "http://127.0.0.1:8091/",
       "total": len(items), "screenshots": items}
(ROOT / "deployed_index.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({"total": len(items)}, ensure_ascii=False))
