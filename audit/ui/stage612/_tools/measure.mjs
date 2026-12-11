import { start } from "./cdp.mjs";
const BASE="http://127.0.0.1:8091/"; const TOOLS="C:/Users/nick/Documents/fund/fund/audit/ui/stage612/_tools";
const s = await start({ userDataDir: TOOLS + "/profile-c4" });
async function settle(ms=900){ await s.waitFor("!document.querySelector('#main .loading')",20000,250); await new Promise(r=>setTimeout(r,ms)); }
async function go(h,ms=1200){ await s.eval(`location.hash="${h}"`); await new Promise(r=>setTimeout(r,350)); await settle(ms); }
const out={};
try{
  await s.setViewport(1440,900);
  await s.goto(BASE+"#/overview",3000); await settle(1500);
  out.hero = await s.eval(`(() => { const h=document.querySelector('#main .hero'); const m=h.querySelector('.hero-main'); return {heroW: Math.round(h.clientWidth), mainW: Math.round(m.clientWidth), statsW: Math.round(h.querySelector('.hero-stats').clientWidth), emptyPct: Math.round(100*(1-m.clientWidth/h.clientWidth))}; })()`);
  out.tables = {};
  for (const [k,h] of [["rankings","#/rankings"],["locked","#/locked"],["watchlist","#/watchlist"],["api_health","#/api-health"],["quality","#/quality"],["tracker","#/tracker"],["fund","#/fund/472007"]]) {
    await go(h,1300);
    out.tables[k] = await s.eval(`(() => Array.from(document.querySelectorAll('.table-wrap')).map(w => ({cw: w.clientWidth, sw: w.scrollWidth, over: w.scrollWidth - w.clientWidth})).slice(0,3))()`);
  }
  await go("#/api-health",1300);
  out.endpointCell = await s.eval(`(() => { const td=document.querySelector('#main .endpoint'); if(!td) return null; const r=td.getBoundingClientRect(); return {cw: Math.round(td.clientWidth), sw: td.scrollWidth, right: Math.round(r.right), overflow: td.scrollWidth - td.clientWidth}; })()`);
  await go("#/overview",1300);
  out.footer = await s.eval("document.getElementById('foot-ver').innerText");
  await go("#/fund",1300);
  out.fundEntry = await s.eval("JSON.stringify({h1:(document.querySelector('#main h1')||{}).innerText, body: document.getElementById('fund-body').innerText.slice(0,120)})");
  await s.shot("C:/Users/nick/Documents/fund/fund/audit/ui/stage612/baseline/63_fund_entry_desktop.png");
  // rankings table header row count + horizontal cut evidence
  await go("#/rankings",1300);
  out.rankCols = await s.eval("JSON.stringify({cols: document.querySelectorAll('#rank-body thead th').length, headers: Array.from(document.querySelectorAll('#rank-body thead th')).map(t=>t.innerText.trim()).filter(Boolean)})");
  console.log(JSON.stringify(out,null,1));
} finally { await s.close(); }
