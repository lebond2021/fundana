import fs from "node:fs";
const DIR = "C:/Users/nick/Documents/fund/fund/audit/ui/stage612/baseline";
const BASE = "http://127.0.0.1:8091/";
const M = {
 "01": ["#/overview","概览","首屏｜候选池/横截面/筛选漏斗全览","desktop 1440x900"],
 "02": ["#/rankings","榜单","首屏｜稳健榜 33 只，默认排名排序","desktop 1440x900"],
 "03": ["#/tracker","跟踪","首屏｜18 个交易日快照，44 只在榜","desktop 1440x900"],
 "04": ["#/compare","对比","空态｜未输入代码，提示“至少需要 2 只基金”","desktop 1440x900"],
 "05": ["#/watchlist","自选（页内标题“收藏”）","已有 4 只自选（真实存量数据）","desktop 1440x900"],
 "06": ["#/locked","持有期","首屏｜14 只持有期受限基金","desktop 1440x900"],
 "07": ["#/research","研究","首屏｜1095 天影子榜未生成 + 增强观察池","desktop 1440x900"],
 "08": ["#/diagnostics","诊断","首屏｜12 个诊断 CSV 卡片","desktop 1440x900"],
 "09": ["#/quality","质量","首屏｜默认 90 天窗口","desktop 1440x900"],
 "10": ["#/alerts","告警","首屏｜全部榜单告警","desktop 1440x900"],
 "11": ["#/api-health","API健康","首屏｜7 天窗口，21 个接口","desktop 1440x900"],
 "12": ["#/forward","前瞻","首屏｜24 个 cohort，LEVEL_2","desktop 1440x900"],
 "13": ["#/report","报告","首屏｜generation 100，summary.md 原文","desktop 1440x900"],
 "14": ["#/runs","运行","首屏｜运行历史与抓取状态","desktop 1440x900"],
 "15": ["#/database","数据库","首屏｜存储占用","desktop 1440x900"],
 "16": ["#/fund/472007","基金详情","首屏｜汇添富利率债 概览 tab","desktop 1440x900"],
 "17": ["#/overview","概览","整页长图 1440x3072","desktop 1440x3072"],
 "18": ["#/rankings","榜单","整页长图 1440x1133","desktop 1440x1133"],
 "19": ["#/fund/472007","基金详情","整页长图 1440x1626","desktop 1440x1626"],
 "20": ["#/quality","质量","整页长图 1440x2523","desktop 1440x2523"],
 "21": ["#/diagnostics","诊断","整页长图（内容不足一屏，与首屏相同）","desktop 1440x900"],
 "22": ["#/research","研究","整页长图 1440x2805","desktop 1440x2805"],
 "23": ["#/forward","前瞻","整页长图 1440x2571","desktop 1440x2571"],
 "24": ["#/tracker","跟踪","整页长图 1440x1049","desktop 1440x1049"],
 "25": ["#/locked","持有期","整页长图 1440x1338","desktop 1440x1338"],
 "26": ["#/report","报告","整页长图 1440x3789","desktop 1440x3789"],
 "27": ["#/api-health","API健康","整页长图 1440x2882","desktop 1440x2882"],
 "28": ["#/compare?codes=472007,013492,011961","对比","3 只基金对比｜首屏（归一化净值）","desktop 1440x900"],
 "29": ["#/compare?codes=472007,013492,011961","对比","3 只基金对比｜整页 1440x1779","desktop 1440x1779"],
 "30": ["#/rankings?board=bond_core","榜单","交互｜切到收益精选（10），实际 10 行","desktop 1440x900"],
 "31": ["#/rankings?board=bond_long","榜单","交互｜切到长期核心（观察），20 只","desktop 1440x900"],
 "32": ["#/rankings?board=bond_enhanced_watch","榜单","交互｜切到增强观察池（研究），显示 36/398","desktop 1440x900"],
 "33": ["#/rankings?sort=annual_1y&order=desc","榜单","交互｜按 1 年年化排序（下拉联动地址栏）","desktop 1440x900"],
 "34": ["#/rankings?q=易方达","榜单","交互｜搜索“易方达”后筛选","desktop 1440x900"],
 "35": ["#/rankings?q=zzzzzz","榜单","空态｜无匹配结果，仅“暂无数据”","desktop 1440x900"],
 "36": ["#/rankings?dedupe=1","榜单","交互｜同家族只显示一只","desktop 1440x900"],
 "37": ["#/fund/472007?tab=decision","基金详情","决策 tab｜排名走势 + 决策快照","desktop 1440x900"],
 "38": ["#/fund/472007?tab=performance","基金详情","业绩 tab｜年度收益/区间涨跌","desktop 1440x900"],
 "39": ["#/fund/472007?tab=nav","基金详情","净值明细 tab｜逐日净值与分页","desktop 1440x900"],
 "40": ["#/fund/472007?tab=risk","基金详情","风险 tab｜回撤与尾部风险","desktop 1440x900"],
 "41": ["#/fund/472007?tab=holdings","基金详情","持仓 tab｜债券持仓（最近报告期）","desktop 1440x900"],
 "42": ["#/fund/472007?tab=fees","基金详情","费用 tab｜费率阶梯与到手收益情景","desktop 1440x900"],
 "43": ["#/fund/472007?tab=profile","基金详情","档案 tab｜经理与基本信息","desktop 1440x900"],
 "45": ["#/fund/999999","基金详情","异常态｜不存在的代码，页面仅显示裸错误码","desktop 1440x900"],
 "46": ["#/diagnostics","诊断","交互｜点击 family_duplicates.csv 预览前 500 行","desktop 1440x900"],
 "47": ["#/research","研究","缺失态｜切到 365 天，影子榜未生成提示","desktop 1440x900"],
 "48": ["#/quality","质量","交互｜切到 7 天窗口","desktop 1440x900"],
 "49": ["#/api-health","API健康","交互｜切到 1 天窗口","desktop 1440x900"],
 "50": ["#/alerts","告警","交互｜筛选“收益精选 10”榜","desktop 1440x900"],
 "51": ["#/locked","持有期","交互｜持有期档位 366–730 天","desktop 1440x900"],
 "52": ["#/tracker","跟踪","交互｜勾选“含已退出”","desktop 1440x900"],
 "53": ["#/overview","概览","交互｜顶部全局搜索“易方达”下拉 8 条结果","desktop 1440x900"],
 "54": ["#/overview","概览","移动首屏｜整页被撑到 461px 布局宽（缩放 ≈0.85）","mobile 390x844"],
 "55": ["#/rankings","榜单","移动首屏｜导航 810px 内容塞进 362px 横向滚动","mobile 390x844"],
 "56": ["#/fund/472007","基金详情","移动首屏｜九周期表横向滚动，列被截断","mobile 390x844"],
 "57": ["#/quality","质量","移动首屏","mobile 390x844"],
 "58": ["#/diagnostics","诊断","移动首屏｜卡片单列","mobile 390x844"],
 "59": ["#/forward","前瞻","移动首屏｜cohort 表横向滚动","mobile 390x844"],
 "60": ["#/locked","持有期","移动首屏｜筛选器换行堆叠","mobile 390x844"],
 "61": ["#/fund/004401?tab=decision","基金详情","决策 tab｜未入选基金（无 details 可展开证据）","desktop 1440x900"],
 "63": ["#/fund","基金详情入口","状态残留｜未带代码时仍显示上一只基金而非输入页","desktop 1440x900"],
};
const files = fs.readdirSync(DIR).filter(f => f.endsWith(".png")).sort();
function isoLocal(d) {
  const p = (n) => String(n).padStart(2, "0");
  const off = -d.getTimezoneOffset();
  const sign = off >= 0 ? "+" : "-";
  const oh = p(Math.floor(Math.abs(off) / 60)), om = p(Math.abs(off) % 60);
  return `${d.getFullYear()}-${p(d.getMonth()+1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}${sign}${oh}:${om}`;
}
const items = [];
for (const f of files) {
  const key = f.slice(0, 2);
  const m = M[key];
  if (!m) { console.log("UNMAPPED", f); continue; }
  const st = fs.statSync(DIR + "/" + f);
  items.push({
    screenshot_id: f.replace(/\.png$/, ""),
    relative_path: "audit/ui/stage612/baseline/" + f,
    route: m[0].split("?")[0],
    page_name: m[1],
    scenario: m[2],
    viewport: m[3],
    capture_time: isoLocal(st.mtime),
    url: BASE + m[0],
  });
}
fs.writeFileSync("C:/Users/nick/Documents/fund/fund/audit/ui/stage612/baseline_index.json", JSON.stringify({ generated_at: isoLocal(new Date()), base_url: BASE, total: items.length, screenshots: items }, null, 1));
console.log("indexed", items.length, "unmapped:", files.filter(f=>!M[f.slice(0,2)]).join(","));
