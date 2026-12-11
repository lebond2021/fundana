import { start } from "../../stage612/_tools/cdp.mjs";
import fs from "node:fs";
const BASE = "http://127.0.0.1:8091/";
const ROOT = "C:/Users/nick/Documents/fund/fund/audit/ui/stage614";
const OUT = ROOT + "/deployed_full";
const TOOLS = ROOT + "/_tools";
fs.mkdirSync(OUT, { recursive: true });
const s = await start({ userDataDir: TOOLS + "/_profile", port: 9346 });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const settle = async (ms) => {
  try { await s.waitFor("!document.querySelector('#main .loading')", 25000, 250); } catch (e) {}
  await sleep(ms || 1200);
};
const ROUTES = [
  ["overview", "概览"], ["rankings", "榜单"], ["tracker", "跟踪"], ["research", "研究"],
  ["watchlist", "自选"], ["compare", "对比"], ["locked", "持有期"], ["forward", "前瞻"],
  ["report", "报告"], ["diagnostics", "诊断"], ["quality", "质量"], ["alerts", "告警"],
  ["api-health", "API健康"], ["runs", "运行"], ["database", "数据库"]
];
const facts = { captured_at: new Date().toISOString(), base: BASE, image: null, shots: [], errors: [] };
const probe = async () => s.eval("(() => { const m=document.querySelector('#main'); const t=m?m.querySelector('table'):null; const th=t?[...t.querySelectorAll('thead th')].map(x=>x.textContent.trim()):[]; const r1=t&&t.querySelector('tbody tr'); const cells=r1?[...r1.children].map(x=>x.textContent.trim().slice(0,24)):[]; const tb=t?Math.round(t.getBoundingClientRect().top):null; const fr=r1?Math.round(r1.getBoundingClientRect().top):null; const empty=m?!!m.querySelector('.empty,.empty-state'):false; return { h1: (m&&m.querySelector('h1')?m.querySelector('h1').textContent.trim():''), text_len: m?m.innerText.length:0, tables: m?m.querySelectorAll('table').length:0, thead: th.slice(0,16), first_row: cells.slice(0,16), table_top: tb, first_row_top: fr, empty_state: empty, scroll_h: document.documentElement.scrollHeight, viewport: [window.innerWidth, window.innerHeight] }; })()");
const grab = async (name, route, viewport, extra) => {
  let info = {};
  try { info = await probe(); } catch (e) { facts.errors.push(name + ": " + String(e).slice(0, 120)); }
  await s.shot(OUT + "/" + name + ".png");
  facts.shots.push({ file: name + ".png", route, viewport, ...info, ...(extra || {}) });
};
try {
  const meta = await s.eval("(() => { const b=document.querySelector('meta[name=app-version]'); return { title: document.title, version: b?b.content:null }; })()");
  facts.title = meta.title;
  await s.setViewport(1440, 900);
  for (const [route, label] of ROUTES) {
    await s.goto(BASE + "#/" + route, 2600); await settle(1500);
    await grab("desktop_" + route, route, [1440, 900], { label });
  }
  // 旅程 1：榜单九榜切换 + 列开关 + 排序
  await s.goto(BASE + "#/rankings", 2500); await settle(1500);
  const boards = await s.eval("(() => { const sel=document.querySelector('#board-select'); return sel?[...sel.options].map(o=>o.value):[]; })()");
  facts.boards = boards;
  const boardShots = [];
  for (const b of boards.slice(0, 9)) {
    await s.eval("(() => { const sel=document.querySelector('#board-select'); if(!sel) return 0; sel.value='" + b + "'; sel.dispatchEvent(new Event('change',{bubbles:true})); return 1; })()");
    await settle(1400);
    const name = "journey_board_" + b;
    await grab(name, "rankings", [1440, 900], { board: b });
    boardShots.push(name + ".png");
  }
  facts.board_shots = boardShots;
  await s.eval("(() => { const b=document.querySelector('#col-toggle'); if(b) b.click(); return 1; })()");
  await settle(1000);
  await grab("journey_rankings_all_columns", "rankings", [1440, 900], { toggle: "all" });
  // 旅程 2：基金详情标签组
  await s.goto(BASE + "#/fund/472007", 3000); await settle(1600);
  const tabs = await s.eval("(() => [...document.querySelectorAll('#main [data-fund-tab], #main .tab, #main button[data-tab]')].map(x=>x.textContent.trim()).filter(Boolean).slice(0,12))()");
  facts.fund_tabs = tabs;
  await grab("journey_fund_472007_overview", "fund/472007", [1440, 900], { tab: 0 });
  for (let i = 1; i < Math.min(tabs.length, 6); i++) {
    await s.eval("(() => { const t=[...document.querySelectorAll('#main [data-fund-tab], #main .tab, #main button[data-tab]')][" + i + "]; if(t) t.click(); return 1; })()");
    await settle(1100);
    await grab("journey_fund_tab_" + i, "fund/472007", [1440, 900], { tab: i, label: tabs[i] });
  }
  // 旅程 3：搜索
  await s.goto(BASE + "#/overview", 2200); await settle(1200);
  const hasSearch = await s.eval("(() => { const i=document.querySelector('#search, input[type=search]'); if(!i) return 0; i.value='472007'; i.dispatchEvent(new Event('input',{bubbles:true})); return 1; })()");
  facts.search_present = !!hasSearch;
  await settle(1200);
  await grab("journey_search_472007", "overview", [1440, 900], { search: "472007" });
  // 旅程 4：更多菜单（桌面）
  await s.eval("(() => { const b=document.querySelector('#nav-more-btn'); if(b) b.click(); return 1; })()");
  await settle(700);
  await grab("journey_nav_more_desktop", "overview", [1440, 900], { nav_more: true });
  // 移动端
  await s.setViewport(390, 844);
  for (const [route, label] of [["overview", "概览"], ["rankings", "榜单"], ["fund/472007", "基金详情"], ["quality", "质量"]]) {
    await s.goto(BASE + "#/" + route, 2600); await settle(1600);
    await grab("mobile_" + route.replace("/", "_"), route, [390, 844], { label });
  }
  await s.eval("(() => { const b=document.querySelector('#nav-more-btn'); if(b) b.click(); return 1; })()");
  await settle(700);
  await grab("mobile_nav_more", "overview", [390, 844], { nav_more: true });
  // 移动端导航不重叠断言：取导航项矩形，检测两两相交
  const overlap = await s.eval("(() => { const items=[...document.querySelectorAll('#nav-more a, nav a')].filter(a=>a.offsetParent!==null); const rs=items.map(a=>({t:a.textContent.trim(), r:a.getBoundingClientRect()})); const bad=[]; for(let i=0;i<rs.length;i++) for(let j=i+1;j<rs.length;j++){ const a=rs[i].r,b=rs[j].r; const ix=Math.min(a.right,b.right)-Math.max(a.left,b.left); const iy=Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top); if(ix>2&&iy>2) bad.push([rs[i].t,rs[j].t]); } return { n: rs.length, overlaps: bad.slice(0,6) }; })()");
  facts.mobile_nav_overlap = overlap;
  facts.ok = true;
} catch (e) {
  facts.error = String(e).slice(0, 500);
} finally {
  fs.writeFileSync(TOOLS + "/capture_full_facts.json", JSON.stringify(facts, null, 1));
  await s.close();
}
console.log(JSON.stringify({ ok: facts.ok, error: facts.error, shots: facts.shots.length, boards: (facts.boards || []).length, errors: facts.errors.length }));
