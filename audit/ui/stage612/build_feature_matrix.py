# -*- coding: utf-8 -*-
"""Stage 6.12：功能入口矩阵（真实测试 + 截图证据）。

字段：feature_id / name / audience / backend / frontend / entry_path /
availability / data_status / permission_effect / test / screenshot / action / notes
availability: working / research_only / partial / write_untested / broken
"""
import json, pathlib, datetime

BASE = "http://127.0.0.1:8091/"
NAV = "web/index.html:17-33"
rows = [
 ("F01","全市场横截面概览","投资决策","/overview /publications/current /coverage/status","w/index.html#/overview renderOverview app.js:887","顶部导航「概览」","working","真实：候选池 9,215，正式净值日 2026-12-10，覆盖状态「证据未就绪（无冻结覆盖证据）」","只读","部署后实拍 + /coverage/status 比对","deployed/dep_overview_desktop.png","none","覆盖行已改为只读 coverage 结构（UI-A）"),
 ("F02","榜单浏览与筛选（9 榜）","投资决策","/rankings /meta/boards","app.js:1334","导航「榜单」","working","真实：稳健 33/增强 11/长期 20/核心 43/收益 10/新锐 30/观察 106/持有期 14/增强观察 398","只读（星标除外）","9 榜逐一切换 + 排序/搜索/去重","deployed/dep_rankings_desktop.png","sticky 首列 + 横向滚动提示（UI-F）","31 列表格 1440 下仍横向滚动，属设计取舍"),
 ("F03","单只基金详情（10 页签）","投资决策","/funds/{code} + /peer /nav /periods /drawdown","app.js:1506","榜单行 / 搜索 / 手动输入","working","真实：472007 各页签有数据；九周期表可横向滚动","只读（星标为写，未测）","10 页签 + ?tab= 深链","deployed/dep_fund_472007_desktop.png","none",""),
 ("F04","多基金对比","投资决策","/compare?codes=","app.js:2947","导航「对比」/ 榜单勾选","working","真实 3 只归一化净值与年度收益","只读","输入 3 只实测；1 只给「至少 2 只」提示","baseline/28_compare_3funds_desktop.png","none",""),
 ("F05","自选列表","投资决策","/watchlist","app.js:3087","导航「自选」","working","真实存量 4 只","只读（增删为写）","读取实测；增删未触发","baseline/05_watchlist_desktop.png","none","写操作需人工确认，本轮未测"),
 ("F06","加/删自选与星标","投资决策","POST /watchlist、DELETE /watchlist/{code}","app.js:295 / 103 / 3167","星标按钮 / 加入收藏","write_untested","存量可见，写入未验证","写：改变自选表","代码审阅（fetch 方法/路径）","—","需人工点选","只验证了入口存在，未验证落库"),
 ("F07","持有期受限清单","投资决策","/locked","app.js:2821","导航「持有期」","working","真实 14 只；档位 9/2/0/0 + 未判定 3","只读","档位切换 + 导出未点","baseline/25_locked_full.png","none",""),
 ("F08","跨交易日跟踪榜","研究/决策","/tracker","app.js:1257","导航「跟踪」","working","真实 18 个交易日、44 在榜、237 已退出","只读","勾选「含已退出」实测","deployed/dep_tracker_desktop.png","口径说明改为按交易日累积（UI-C）","频率仍恒 100%，区分度未生效"),
 ("F09","增强债影子榜（换窗口复算）","研究","/research/enhanced_shadow?window=","app.js:3282","研究页窗口下拉","research_only","365/730/1095/1825 均未生成（404），页面给缺失提示","只读","四个窗口逐一点击","baseline/47_research_window365_missing.png","缺失提示去重、<code> 正常渲染（UI-B）","需先跑 fundana shadow"),
 ("F10","增强观察池（near-miss）","研究","/research/enhanced_watch","app.js:3282 / 榜单第 9 键","研究页 / 榜单按钮","research_only","真实 398 只；页面表显示全部（分页）","只读","研究页与榜单两入口对比","deployed/dep_research_desktop.png","正式榜数量改读后端（UI-B）",""),
 ("F11","v9/v10 排序影子","研究","/research/shadow_rank?limit=40","app.js:3282","研究页第二段","research_only","真实重合度 meta + 40 行","只读","读取实测","baseline/22_research_full.png","none",""),
 ("F12","v9/v10 影子前瞻","研究","/shadow-forward/summary","app.js:3282","研究页第三段","research_only","真实 cohort 统计","只读","读取实测","baseline/22_research_full.png","none",""),
 ("F13","诊断 CSV 预览","研究/数据","/diagnostics /diagnostics/{name}","app.js:3518","导航「诊断」→ 卡片","working","真实 11 个文件；最大 coverage.csv 21.7MB 仅预览 500 行","只读","点开 family_duplicates.csv 实测","baseline/46_diag_preview.png","none",""),
 ("F14","数据质量与发布门禁","运维/数据","/quality","app.js:430","导航「质量」","working","真实 4 卡 + 6 表；7/30/90 天切换","只读","三个窗口切换","baseline/09_quality_desktop.png","none",""),
 ("F15","幸存者偏差诊断","研究/数据","/survivorship","app.js:430 页尾","质量页最下方","working","真实公布目录快照口径","只读","读取实测","baseline/20_quality_full.png","none",""),
 ("F16","产品告警","投资决策","/alerts","app.js:737","导航「告警」","working","真实 15 条明细 + 榜筛选","只读","榜筛选实测","baseline/10_alerts_desktop.png","none",""),
 ("F17","API 健康","运维","/api-health /healthz","app.js:599","导航「API健康」","partial","21 接口中 9 个 label 为「未知来源」；healthz 独立可用（82 表）","只读","1/7/30 天切换","baseline/11_api_health_desktop.png","none","标签缺失属数据侧"),
 ("F18","前瞻验证（cohort）","研究","/forward/summary","app.js:314","导航「前瞻」","working","真实 24 cohort、22,903 matured / 27,395 not_ready","只读","读取实测","baseline/23_forward_full.png","none","证据等级 LEVEL_2 外露英文枚举"),
 ("F19","发布报告与产物","运维/数据","/publications/current /publications/files/{path}","app.js:3234","导航「报告」","working","真实 250 文件 / 27.37MB；summary.md 以 <pre> 原文显示","只读","读取实测","baseline/26_report_full.png","none","Markdown 未渲染"),
 ("F20","运行状态与溯源","运维","/runs?limit=30 /operations/status","app.js:3175","导航「运行」","working","真实 30 行运行历史 + 抓取状态","只读","读取实测","baseline/14_runs_desktop.png","none",""),
 ("F21","数据库与存储","运维","/stats/storage","app.js:2912","导航「数据库」","working","真实占用构成","只读","读取实测","baseline/15_database_desktop.png","none",""),
 ("F22","全局基金搜索","投资决策","/search?q=&limit=8","web/index.html 顶栏 + app.js","顶栏搜索框","working","真实下拉 8 条","只读","输入「易方达」实测","baseline/53_global_search.png","none",""),
 ("F23","榜单/持有期导出 CSV","投资/研究","无（前端生成）","app.js 工具条","「导出 CSV」","write_untested","未点击（会触发下载）","前端生成并下载","代码审阅","—","未实测","入口存在，未验证内容"),
 ("F24","报告文件下载","运维","/publications/files/{path}","app.js:3234","文件清单行","write_untested","未点击","GET 下载","代码审阅","—","未实测",""),
 ("F25","详情页 tab 深链","投资决策","—","app.js replaceState","详情页页签","working","?tab= 刷新后保持","只读","带 ?tab=decision 直达实测","baseline/37_fund_decision.png","none",""),
 ("F26","覆盖证据状态（F-78）","投资/运维","/coverage/status /overview.data.coverage /publications/current.meta.coverage","app.js:56-110 coverageParts","概览 hero / 榜单 meta / 质量页","working","真实：qualified=false / status=unverified / blocked_by=coverage_evidence_missing（gen100 上下文建于 0064 前）","只读","三处显示与 API 逐字段比对","deployed/dep_overview_desktop.png","新增（UI-A）","下一次真实发布后应变 qualified 或明确 blocked"),
 ("F27","不存在代码的空态","投资决策","/funds/{code} 404","app.js loadFund","手动输入错误代码","working","真实空态：原因说明 + 返回榜单 / 重新输入 / 搜索","只读","访问 #/fund/999999 实测","deployed/dep_fund_999999_desktop.png","新增（UI-D）",""),
]

out = []
for r in rows:
    out.append(dict(zip(["feature_id","name","audience","backend","frontend","entry_path","availability",
                         "data_status","permission_effect","test","screenshot","action","notes"], r)))
payload = {
 "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
 "environment": "production docker fundana:1.0.19 " + BASE,
 "git_sha": "9f4d35e",
 "image_id": "sha256:e4363c43529a321eb936cea272d9ad73de36d61352c12240fe6a64229fb00ae1",
 "publication_id": "19d13f5a71a5469fa7a93078370b418a",
 "data_as_of": "2026-12-10",
 "field_doc": ["feature_id","name","audience","backend","frontend","entry_path","availability",
               "data_status","permission_effect","test","screenshot","action","notes"],
 "counts": {},
 "features": out,
}
for it in out:
    payload["counts"][it["availability"]] = payload["counts"].get(it["availability"], 0) + 1
p = pathlib.Path("audit/ui/stage612/feature_entry_matrix.json")
p.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({"features": len(out), "counts": payload["counts"]}, ensure_ascii=False))
