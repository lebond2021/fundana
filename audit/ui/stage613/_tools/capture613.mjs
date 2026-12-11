import { start } from "../../stage612/_tools/cdp.mjs";
import fs from "node:fs";
const BASE = "http://127.0.0.1:8091/";
const OUT = "C:/Users/nick/Documents/fund/fund/audit/ui/stage613/deployed";
const TOOLS = "C:/Users/nick/Documents/fund/fund/audit/ui/stage613/_tools";
fs.mkdirSync(OUT, { recursive: true });
const s = await start({ userDataDir: TOOLS + "/profile-dep613", port: 9341 });
const facts = { captured_at: new Date().toISOString(), routes: {}, errors: [] };
const settle = async (ms = 700) => {
  try { await s.waitFor("!document.querySelector('#main .loading')", 20000, 250); } catch (e) {}
  await new Promise((r) => setTimeout(r, ms));
};
const go = async (hash, ms = 1100) => {
  await s.eval('location.hash="' + hash + '"');
  await new Promise((r) => setTimeout(r, 350));
  await settle(ms);
  await s.eval("window.scrollTo(0,0)");
};
const routes = [
  ["overview", "#/overview"], ["rankings", "#/rankings"], ["tracker", "#/tracker"],
  ["compare", "#/compare"], ["watchlist", "#/watchlist"], ["fund", "#/fund/472007"],
  ["research", "#/research"], ["forward", "#/forward"], ["report", "#/report"],
  ["diagnostics", "#/diagnostics"], ["quality", "#/quality"], ["alerts", "#/alerts"],
  ["api-health", "#/api-health"], ["runs", "#/runs"], ["database", "#/database"],
  ["locked", "#/locked"],
];
try {
  await s.setViewport(1440, 900);
  await s.goto(BASE + "#/overview", 3500);
  await settle(1800);
  const meta = await s.eval("fetch('/api/v1/coverage/status').then(r=>r.json()).then(j=>JSON.stringify(j.data))");
  facts.coverageStatus = JSON.parse(meta);
  facts.publication = await s.eval("fetch('/api/v1/meta/datasets').then(r=>r.json()).then(j=>JSON.stringify(j.data.publication))");
  facts.datasets = await s.eval("fetch('/api/v1/meta/datasets').then(r=>r.json()).then(j=>JSON.stringify(j.data.datasets.map(d=>[d.dataset,d.as_of,d.status])))");
  for (const [name, hash] of routes) {
    try {
      await go(hash, 1300);
      const f = await s.eval("(() => ({title: document.title, active: (document.querySelector('#nav a.active')||{}).textContent || null, sub: ((document.querySelector('#main .sub')||{}).innerText||'').slice(0,200), head: document.querySelector('#main').innerText.replace(/\\n+/g,' | ').slice(0,400), scW: document.documentElement.scrollWidth, inW: innerWidth, tabs: Array.from(document.querySelectorAll('#main .tabs button, #main .tab')).map(b=>b.textContent.trim()).slice(0,20), toc: !!document.querySelector('.md-toc')}))()");
      facts.routes[name] = f;
      await s.shot(OUT + "/dep613_" + name + "_desktop.png");
    } catch (e) { facts.errors.push(name + ": " + String(e).slice(0, 200)); }
  }
  // 交互：状态栏展开
  try {
    await go("#/overview", 1200);
    await s.eval("(() => { const d=document.querySelector('#status-bar details'); if(d) d.open=true; return !!d; })()");
    await new Promise((r) => setTimeout(r, 600));
    facts.statusBar = await s.eval("(() => { const e=document.querySelector('#status-bar'); return e? {text:e.innerText.replace(/\\n+/g,' | ').slice(0,600), rows: e.querySelectorAll('tbody tr').length} : null; })()");
    await s.shot(OUT + "/dep613_overview_statusbar_open_desktop.png");
  } catch (e) { facts.errors.push("statusbar: " + String(e).slice(0, 200)); }
  // 交互：榜单列切换
  try {
    await go("#/rankings", 1400);
    const before = await s.eval("document.querySelectorAll('#main table thead th').length");
    await s.eval("(() => { const b=document.getElementById('col-toggle'); if(b) b.click(); return !!b; })()");
    await new Promise((r) => setTimeout(r, 700));
    const after = await s.eval("document.querySelectorAll('#main table thead th').length");
    facts.rankCols = { before, after };
    await s.shot(OUT + "/dep613_rankings_allcols_desktop.png");
  } catch (e) { facts.errors.push("rankcols: " + String(e).slice(0, 200)); }
  // 交互：详情页标签
  try {
    await go("#/fund/472007", 1400);
    const clicked = await s.eval("(() => { const bs=Array.from(document.querySelectorAll('#main button, #main .tab')); const b=bs.find(x=>/风险/.test(x.textContent)); if(b){b.click(); return b.textContent.trim();} return null; })()");
    await new Promise((r) => setTimeout(r, 900));
    facts.fundTab = clicked;
    await s.shot(OUT + "/dep613_fund_risk_desktop.png");
  } catch (e) { facts.errors.push("fundtab: " + String(e).slice(0, 200)); }
  // 移动端
  await s.setViewport(390, 844);
  for (const [name, hash] of [["overview", "#/overview"], ["rankings", "#/rankings"], ["fund", "#/fund/472007"], ["report", "#/report"], ["diagnostics", "#/diagnostics"]]) {
    try {
      await s.goto(BASE + hash, 2600);
      await settle(1500);
      facts.routes["m_" + name] = await s.eval("(() => ({scW: document.documentElement.scrollWidth, inW: innerWidth, vv: visualViewport && visualViewport.scale, head: document.querySelector('#main').innerText.replace(/\\n+/g,' | ').slice(0,200)}))()");
      await s.shot(OUT + "/dep613_" + name + "_mobile.png");
    } catch (e) { facts.errors.push("m_" + name + ": " + String(e).slice(0, 200)); }
  }
  console.log(JSON.stringify(facts, null, 1));
  fs.writeFileSync(TOOLS + "/deployed_facts.json", JSON.stringify(facts, null, 1));
} finally { await s.close(); }
