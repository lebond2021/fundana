import { start } from "../../stage612/_tools/cdp.mjs";
import fs from "node:fs";
const BASE = "http://127.0.0.1:8091/";
const OUT = "C:/Users/nick/Documents/fund/fund/audit/ui/stage613/deployed";
const TOOLS = "C:/Users/nick/Documents/fund/fund/audit/ui/stage613/_tools";
fs.mkdirSync(OUT, { recursive: true });
const s = await start({ userDataDir: TOOLS + "/profile-dep613b", port: 9342 });
const facts = { captured_at: new Date().toISOString(), shots: [], errors: [] };
const settle = async (ms = 700) => { try { await s.waitFor("!document.querySelector('#main .loading')", 20000, 250); } catch (e) {} await new Promise((r) => setTimeout(r, ms)); };
const go = async (hash, ms = 1100) => { await s.eval('location.hash="' + hash + '"'); await new Promise((r) => setTimeout(r, 350)); await settle(ms); await s.eval("window.scrollTo(0,0)"); };
const env = {};
const routes = [
  ["overview", "#/overview", ["UI-01","UI-02"], "概览：KPI + 数据就绪状态栏（UI-02）"],
  ["rankings", "#/rankings", ["UI-01","UI-03"], "榜单：默认 13 列，含可申购状态（UI-03）"],
  ["tracker", "#/tracker", ["UI-01"], "跟踪：发布台账"],
  ["compare", "#/compare", ["UI-01"], "对比：多基金横向指标"],
  ["watchlist", "#/watchlist", ["UI-01"], "自选：本地关注列表"],
  ["fund", "#/fund/472007", ["UI-01","UI-04"], "基金详情：合并标签页与九周期年化提示（UI-04）"],
  ["research", "#/research", ["UI-05"], "研究：报告 Markdown 渲染与中文状态（UI-05）"],
  ["forward", "#/forward", ["UI-01"], "前瞻：前瞻观察与成熟度"],
  ["report", "#/report", ["UI-05"], "报告：发布产物浏览与下载"],
  ["diagnostics", "#/diagnostics", ["UI-06"], "诊断：运行诊断（未知状态不映射为正常）"],
  ["quality", "#/quality", ["UI-06"], "质量：数据质量分项"],
  ["alerts", "#/alerts", ["UI-06"], "告警：门禁与异常"],
  ["api-health", "#/api-health", ["UI-06"], "API 健康：端点探测"],
  ["runs", "#/runs", ["UI-06"], "运行：run/run_context 列表"],
  ["database", "#/database", ["UI-06"], "数据库：表与迁移"],
  ["locked", "#/locked", ["UI-01"], "持有期受限：锁定份额视图"],
];
try {
  await s.setViewport(1440, 900);
  await s.goto(BASE + "#/overview", 3500);
  await settle(1800);
  env.healthz = JSON.parse(await s.eval("fetch('/api/v1/healthz').then(r=>r.json()).then(j=>JSON.stringify(j.data))"));
  env.coverage = JSON.parse(await s.eval("fetch('/api/v1/coverage/status').then(r=>r.json()).then(j=>JSON.stringify(j.data))"));
  const ds = JSON.parse(await s.eval("fetch('/api/v1/meta/datasets').then(r=>r.json()).then(j=>JSON.stringify(j.data))"));
  env.publication = ds.publication;
  env.datasets = ds.datasets.map((d) => ({ dataset: d.dataset, as_of: d.as_of, status: d.status, lag_days: d.lag_days }));
  const push = (file, route, viewport, feature_ids, note) => facts.shots.push({ file: "deployed/" + file, route, viewport, feature_ids, note, captured_at: new Date().toISOString() });
  for (const [name, hash, fids, note] of routes) {
    try {
      await go(hash, 1300);
      const f = await s.eval("(() => ({title: document.title, active: (document.querySelector('#nav a.active')||{}).textContent || null, sub: ((document.querySelector('#main .sub')||{}).innerText||'').slice(0,200), head: document.querySelector('#main').innerText.replace(/\\n+/g,' | ').slice(0,400), scW: document.documentElement.scrollWidth, inW: innerWidth, rows: document.querySelectorAll('#main tbody tr').length}))()");
      facts["route_" + name] = f;
      const file = "dep613_" + name + "_desktop.png";
      await s.shot(OUT + "/" + file);
      push(file, hash, "1440x900", fids, note);
    } catch (e) { facts.errors.push(name + ": " + String(e).slice(0, 200)); }
  }
  try {
    await go("#/overview", 1200);
    await s.eval("(() => { const d=document.querySelector('#status-bar details'); if(d) d.open=true; return !!d; })()");
    await new Promise((r) => setTimeout(r, 600));
    facts.statusBar = await s.eval("(() => { const e=document.querySelector('#status-bar'); return e? {text:e.innerText.replace(/\\n+/g,' | ').slice(0,600), rows: e.querySelectorAll('tbody tr').length} : null; })()");
    await s.shot(OUT + "/dep613_overview_statusbar_open_desktop.png");
    push("dep613_overview_statusbar_open_desktop.png", "#/overview", "1440x900", ["UI-02"], "状态栏展开：10 项数据集 as_of/落库时间/冻结值/状态/滞后");
  } catch (e) { facts.errors.push("statusbar: " + String(e).slice(0, 200)); }
  try {
    await go("#/rankings", 1400);
    const before = await s.eval("document.querySelectorAll('#main table thead th').length");
    await s.eval("(() => { const b=document.getElementById('col-toggle'); if(b) b.click(); return !!b; })()");
    await new Promise((r) => setTimeout(r, 700));
    const after = await s.eval("document.querySelectorAll('#main table thead th').length");
    facts.rankCols = { before, after };
    await s.shot(OUT + "/dep613_rankings_allcols_desktop.png");
    push("dep613_rankings_allcols_desktop.png", "#/rankings", "1440x900", ["UI-03"], "列切换展开全部列（默认 " + before + " 列 → 展开 " + after + " 列）");
  } catch (e) { facts.errors.push("rankcols: " + String(e).slice(0, 200)); }
  try {
    await go("#/fund/472007", 1400);
    const clicked = await s.eval("(() => { const bs=Array.from(document.querySelectorAll('#main button, #main .tab')); const b=bs.find(x=>/风险/.test(x.textContent)); if(b){b.click(); return b.textContent.trim();} return null; })()");
    await new Promise((r) => setTimeout(r, 900));
    facts.fundTab = clicked;
    await s.shot(OUT + "/dep613_fund_risk_desktop.png");
    push("dep613_fund_risk_desktop.png", "#/fund/472007", "1440x900", ["UI-04"], "详情页切换到「" + clicked + "」标签后的内容");
  } catch (e) { facts.errors.push("fundtab: " + String(e).slice(0, 200)); }
  await s.setViewport(390, 844);
  for (const [name, hash, fids, note] of [["overview", "#/overview", ["UI-02"], "移动端概览：状态栏折叠后的首屏信息"], ["rankings", "#/rankings", ["UI-03"], "移动端榜单：首屏可见数据行"], ["fund", "#/fund/472007", ["UI-04"], "移动端详情页"], ["report", "#/report", ["UI-05"], "移动端报告页"], ["diagnostics", "#/diagnostics", ["UI-06"], "移动端诊断页"]]) {
    try {
      await s.goto(BASE + hash, 2600);
      await settle(1500);
      facts["m_" + name] = await s.eval("(() => ({scW: document.documentElement.scrollWidth, inW: innerWidth, vv: visualViewport && visualViewport.scale, head: document.querySelector('#main').innerText.replace(/\\n+/g,' | ').slice(0,200)}))()");
      const file = "dep613_" + name + "_mobile.png";
      await s.shot(OUT + "/" + file);
      push(file, hash, "390x844", fids, note);
    } catch (e) { facts.errors.push("m_" + name + ": " + String(e).slice(0, 200)); }
  }
  facts.env = env;
  console.log(JSON.stringify({ shots: facts.shots.length, errors: facts.errors, healthz: env.healthz, publication: env.publication }, null, 1));
  fs.writeFileSync(TOOLS + "/deployed_facts_1022.json", JSON.stringify(facts, null, 1));
} finally { await s.close(); }