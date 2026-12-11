import { start } from "./cdp.mjs";
import fs from "node:fs";
const BASE = "http://127.0.0.1:8091/";
const OUT = "C:/Users/nick/Documents/fund/fund/audit/ui/stage612/baseline";
const TOOLS = "C:/Users/nick/Documents/fund/fund/audit/ui/stage612/_tools";
const s = await start({ userDataDir: TOOLS + "/profile-c3" });
async function settle(ms = 800) { await s.waitFor("!document.querySelector('#main .loading')", 20000, 250); await new Promise(r=>setTimeout(r,ms)); }
async function go(hash, ms=1000) { await s.eval(`location.hash="${hash}"`); await new Promise(r=>setTimeout(r,350)); await settle(ms); await s.eval("window.scrollTo(0,0)"); }
const facts = {};
try {
  await s.setViewport(390, 844);
  await s.goto(BASE + "#/overview", 3000);
  await settle(1400);
  await s.eval("(() => { const i=document.getElementById('global-search'); i.value=''; i.dispatchEvent(new Event('input',{bubbles:true})); i.blur(); document.getElementById('search-results').hidden=true; })()");
  await new Promise(r=>setTimeout(r,600));
  await s.shot(OUT + "/54_overview_mobile.png");
  facts.overviewMobile = await s.eval(`(() => {
    const W = innerWidth;
    const bad = [];
    document.querySelectorAll("#main *, .topbar *").forEach(e => { const r = e.getBoundingClientRect(); if (r.width > 0 && (r.right > W + 1 || r.left < -1)) bad.push({ tag: e.tagName, cls: (e.className||"").toString().slice(0,40), w: Math.round(r.width), right: Math.round(r.right) }); });
    return { inW: innerWidth, scW: document.documentElement.scrollWidth, vv: visualViewport && visualViewport.scale, bad: bad.slice(0, 8) };
  })()`);
  // clean mobile shots
  for (const [n,h] of [["55_rankings_mobile","#/rankings"],["56_fund_mobile","#/fund/472007"],["57_quality_mobile","#/quality"],["58_diagnostics_mobile","#/diagnostics"],["59_forward_mobile","#/forward"],["60_locked_mobile","#/locked"]]) {
    await go(h, 1300); await s.shot(OUT + "/" + n + ".png");
  }
  facts.navMobile = await s.eval(`(() => { const nav=document.getElementById("nav"); const links=Array.from(nav.querySelectorAll("a")); const last=links[links.length-1].getBoundingClientRect(); return { navW: nav.clientWidth, navScrollW: nav.scrollWidth, lastRight: Math.round(last.right), navOverflow: nav.scrollWidth - nav.clientWidth }; })()`);

  // desktop: non-picked fund decision tab with details
  await s.setViewport(1440, 900);
  await go("#/fund/004401", 1600);
  await s.eval("(() => { const b=Array.from(document.querySelectorAll('#fund-body button')).find(x=>x.innerText.trim()==='决策'); if(b) b.click(); })()");
  await settle(1500);
  facts.fund4401 = await s.eval(`(() => { const box=document.getElementById('fund-tab-body'); return { details: box.querySelectorAll("details").length, texts: Array.from(box.querySelectorAll("h3")).map(h=>h.innerText), hasNotice: !!box.querySelector(".notice") }; })()`);
  await s.shot(OUT + "/61_fund_004401_decision.png");
  if (facts.fund4401.details) {
    await s.eval("(() => { const d=document.querySelector('#fund-tab-body details'); d.open=true; d.scrollIntoView({block:'center'}); })()");
    await new Promise(r=>setTimeout(r,500));
    await s.shot(OUT + "/62_fund_decision_details_expanded.png");
  }
  // text evidence
  await go("#/overview", 1200);
  facts.overviewText = await s.eval("document.querySelector('#main .hero .sub').innerText");
  facts.overviewStats = await s.eval("document.querySelector('#main .hero-stats').innerText.replace(/\\n+/g,' | ')");
  await go("#/tracker", 1200);
  facts.trackerSub = await s.eval("document.querySelector('#main .sub').innerText.slice(0,200)");
  facts.trackerCards = await s.eval("document.getElementById('trk-cards').innerText.replace(/\\n+/g,' | ')");
  await go("#/research", 1400);
  facts.researchWarn = await s.eval("document.querySelector('#main .notice.warn').innerText");
  await go("#/forward", 1400);
  facts.forwardStats = await s.eval("document.querySelector('#main .grid').innerText.replace(/\\n+/g,' | ')");
  await go("#/quality", 1400);
  facts.qualityCards = await s.eval("document.querySelector('#main .grid.cols-4').innerText.replace(/\\n+/g,' | ')");
  await go("#/api-health", 1400);
  facts.healthStats = await s.eval("document.querySelector('#main .grid.cols-4').innerText.replace(/\\n+/g,' | ')");
  facts.healthUnknownSources = await s.eval("Array.from(document.querySelectorAll('#main tbody tr')).filter(tr=>/未知来源/.test(tr.innerText)).map(tr=>tr.innerText.replace(/\\s+/g,' ').slice(0,80))");
  await go("#/report", 1400);
  facts.reportHead = await s.eval("document.querySelector('#main .sub').innerText");
  console.log(JSON.stringify(facts, null, 1));
  fs.writeFileSync(TOOLS + "/facts.json", JSON.stringify(facts, null, 1));
} finally { await s.close(); }
