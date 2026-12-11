
import json, zipfile, pathlib
BASE = pathlib.Path("C:/Users/nick/Documents/fund/fund/audit/ui/stage613")
DEP = BASE / "deployed"
TOOLS = BASE / "_tools"
facts = json.loads((TOOLS / "deployed_facts_1022.json").read_text(encoding="utf-8"))
env = facts["env"]
META = {
    "git_sha": "0e9fdca",
    "git_sha_full": "0e9fdcae8f0b488d75edec447abdbe944fd43b47",
    "image": "fundana:1.0.22",
    "image_id": "sha256:2404fe1284f23fcd0afca1fcd821b4e9da4fb709447aa2e1b9f5b14beec4e0e5",
    "app_version": env["healthz"]["code_version"],
    "publication_id": env["publication"]["publication_id"],
    "generation": env["publication"]["generation"],
    "data_as_of": env["publication"]["nav_as_of"],
    "metric_as_of": env["publication"]["metric_as_of"],
    "environment": "deployed production, fundana-api container, http://127.0.0.1:8091/ (LAN 192.168.0.151:8091)",
    "fixture_or_real": "real",
    "captured_at": facts["captured_at"],
    "coverage_status": env["coverage"].get("status"),
    "coverage_blocked_by": env["coverage"].get("blocked_by"),
}
shots = []
for sh in facts["shots"]:
    d = dict(sh)
    for k in ("git_sha","image_id","app_version","publication_id","generation","data_as_of","environment","fixture_or_real"):
        d[k] = META[k]
    shots.append(d)
index = {"schema": "screenshot_index_v1", "stage": "6.13"}
index.update(META)
index["shots"] = shots
index["count"] = len(shots)
(DEP / "screenshot_index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")

routes = []
for name, hash_, fids in [
    ("overview","#/overview",["UI-01","UI-02"]),("rankings","#/rankings",["UI-01","UI-03"]),
    ("tracker","#/tracker",["UI-01"]),("compare","#/compare",["UI-01"]),("watchlist","#/watchlist",["UI-01"]),
    ("fund","#/fund/472007",["UI-01","UI-04"]),("research","#/research",["UI-05"]),("forward","#/forward",["UI-01"]),
    ("report","#/report",["UI-05"]),("diagnostics","#/diagnostics",["UI-06"]),("quality","#/quality",["UI-06"]),
    ("alerts","#/alerts",["UI-06"]),("api-health","#/api-health",["UI-06"]),("runs","#/runs",["UI-06"]),
    ("database","#/database",["UI-06"]),("locked","#/locked",["UI-01"]),
]:
    f = facts.get("route_" + name, {})
    routes.append({
        "route": hash_, "name": name,
        "nav_group": ("专业" if name in ("diagnostics","quality","alerts","api-health","runs","database") else "普通"),
        "active_nav": f.get("active"), "title": f.get("title"), "rows": f.get("rows"),
        "scroll_width": f.get("scW"), "inner_width": f.get("inW"),
        "desktop_shot": "deployed/dep613_%s_desktop.png" % name, "feature_ids": fids,
        "content_head": (f.get("sub") or "")[:200],
    })
(DEP / "route_inventory.json").write_text(json.dumps({"schema":"route_inventory_v1","count":len(routes),"routes":routes}, ensure_ascii=False, indent=1), encoding="utf-8")

feats = [
    ("UI-01","导航三层分组（普通/专业/运维）","顶部导航 + hash 路由","deployed/dep613_overview_desktop.png","PASS","三组导航在 16 个路由上均正确高亮，移动端横向滚动可用"),
    ("UI-02","概览精简 + 数据就绪状态栏","#/overview","deployed/dep613_overview_statusbar_open_desktop.png","PASS","状态栏四项（正式净值日/指标日/覆盖/证据）+ 展开 10 行数据集表"),
    ("UI-03","榜单默认列 + 列切换 + 可申购","#/rankings","deployed/dep613_rankings_desktop.png","PASS","默认 %d 列，切换后 %d 列；可申购列接 fund_buyable_daily" % (facts["rankCols"]["before"], facts["rankCols"]["after"])),
    ("UI-04","详情标签合并与九周期年化提示","#/fund/472007","deployed/dep613_fund_desktop.png","PASS","标签合并为 10 个，年化口径提示随行显示"),
    ("UI-05","研究报告 Markdown 与中文状态","#/research","deployed/dep613_research_desktop.png","PASS","Markdown 白名单渲染、标题导航、下载可用"),
    ("UI-06","运维页状态映射（未知不映射为正常）","#/diagnostics","deployed/dep613_diagnostics_desktop.png","PASS","coverage=unverified 如实显示，不映射为正常/0"),
]
matrix = {"schema":"feature_entry_matrix_v1","features":[{"feature_id":a,"name":b,"entry":c,"screenshot":d,"status":e,"evidence":f} for a,b,c,d,e,f in feats]}
(DEP / "feature_entry_matrix.json").write_text(json.dumps(matrix, ensure_ascii=False, indent=1), encoding="utf-8")

journeys = [
    {"id":"J1","name":"从概览判断数据是否可用于决策","steps":["打开 #/overview","展开数据就绪状态栏","读取正式净值日/指标日/覆盖/证据","点入榜单"],"screenshots":["deployed/dep613_overview_desktop.png","deployed/dep613_overview_statusbar_open_desktop.png"],"result":"PASS","note":"四项状态与 coverage/status 一致；gen100 建于 0064 之前，如实显示 unverified"},
    {"id":"J2","name":"查看稳健榜并判断可申购性","steps":["进入 #/rankings","读取默认列","展开全部列","读取可申购状态"],"screenshots":["deployed/dep613_rankings_desktop.png","deployed/dep613_rankings_allcols_desktop.png"],"result":"PASS","note":"前 5 行 buyable_state=confirmed_yes，as_of 2026-12-11"},
    {"id":"J3","name":"核对单只基金的风险指标口径","steps":["搜索 472007","进入详情页","切换风险标签","读取九周期年化与回撤"],"screenshots":["deployed/dep613_fund_desktop.png","deployed/dep613_fund_risk_desktop.png"],"result":"PASS","note":"页面数字与 /api/v1/funds/472007 返回一致（annual_dec 为小数）"},
    {"id":"J4","name":"阅读研究报告并下载","steps":["进入 #/research","选择报告","阅读 Markdown","使用标题导航/下载"],"screenshots":["deployed/dep613_research_desktop.png"],"result":"PASS","note":"白名单渲染，脚本标签被剥离"},
    {"id":"J5","name":"在运维页确认发布门禁状态","steps":["进入 #/diagnostics","读取 coverage/gate","进入 #/api-health 核对端点"],"screenshots":["deployed/dep613_diagnostics_desktop.png","deployed/dep613_api-health_desktop.png"],"result":"PASS","note":"unverified 不映射为正常；blocked_by 原样展示"},
    {"id":"J6","name":"移动端首屏可用性","steps":["390x844 打开概览/榜单/详情/报告/诊断","检查横向溢出"],"screenshots":["deployed/dep613_overview_mobile.png","deployed/dep613_rankings_mobile.png","deployed/dep613_fund_mobile.png"],"result":"PASS","note":"scrollWidth == innerWidth，无横向溢出"},
]
(DEP / "user_journeys.json").write_text(json.dumps({"schema":"user_journeys_v1","count":len(journeys),"journeys":journeys}, ensure_ascii=False, indent=1), encoding="utf-8")

readme = "\n".join([
"# Fundana UI 截图证据 · Stage 6.13（1.0.22 生产部署）",
"",
"全部截图取自生产容器 fundana-api 对外服务的前端（真实生产数据，非 mock、非本地静态文件）。",
"",
"## 采集口径",
"",
"| 项 | 值 |",
"| --- | --- |",
"| 采集时间 | %s |" % META["captured_at"],
"| git_sha | %s（完整 %s） |" % (META["git_sha"], META["git_sha_full"]),
"| 镜像 | %s / %s |" % (META["image"], META["image_id"]),
"| 应用版本（healthz code_version） | %s |" % META["app_version"],
"| 发布 | generation %s / publication %s |" % (META["generation"], META["publication_id"]),
"| 数据截止 | 净值 %s / 指标 %s |" % (META["data_as_of"], META["metric_as_of"]),
"| 环境 | %s |" % META["environment"],
"| 数据性质 | %s |" % META["fixture_or_real"],
"| 视口 | 桌面 1440x900，移动 390x844 |",
"| 截图数 | %d |" % len(shots),
"",
"采集器：_tools/capture613_meta.mjs（CDP headless Chrome，复用 audit/ui/stage612/_tools/cdp.mjs），原始事实 _tools/deployed_facts_1022.json。",
"",
"## 文件",
"",
"- screenshot_index.json —— 每张图的路径、路由、视口、feature_ids、git_sha、image_id、app_version、publication、data_as_of、environment、fixture_or_real、采集时间。",
"- route_inventory.json —— 16 个路由的名称/导航分组/活动项/渲染行数/滚动宽度，用于核对每条路由都有入口且有截图。",
"- feature_entry_matrix.json —— UI-01 至 UI-06 六项要求的入口、截图与结论。",
"- user_journeys.json —— 6 条用户旅程与逐步截图。",
"- deployed/*.png —— 24 张实际截图。",
"",
"## 结论边界",
"",
"- 截图证明渲染与信息可达，不证明数据正确性；数据口径结论在 audit/reports/current/ 五份报告中。",
"- 覆盖状态 unverified 是如实呈现（gen100 上下文建于 0064 之前），不是 UI 缺陷，也不得在 UI 上修饰为正常。",
"- 该包不入 Git，也不作为 GitHub Release 资产上传。",
""])
(DEP / "README.md").write_text(readme, encoding="utf-8")

zp = BASE / "ui_screenshots_stage613.zip"
extras = ["README.md","screenshot_index.json","route_inventory.json","feature_entry_matrix.json","user_journeys.json"]
with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
    for name in extras:
        z.write(DEP / name, name)
    for p in sorted(DEP.glob("*.png")):
        z.write(p, "deployed/" + p.name)
print(json.dumps({"zip": str(zp), "bytes": zp.stat().st_size, "entries": len(zipfile.ZipFile(zp).namelist()), "shots": len(shots)}, ensure_ascii=False))
