import { start } from "./cdp.mjs";
import fs from "node:fs";

const BASE = "http://127.0.0.1:8091/";
const OUT = "C:/Users/nick/Documents/fund/fund/audit/ui/stage612/baseline";
const TOOLS = "C:/Users/nick/Documents/fund/fund/audit/ui/stage612/_tools";
const log = [];
const s = await start({ userDataDir: TOOLS + "/profile-c2" });
const errs = [];
s.on("Runtime.exceptionThrown", (p) => errs.push(String(p?.exceptionDetails?.exception?.description || p?.exceptionDetails?.text).slice(0, 200)));

async function settle(ms = 700) {
  await s.waitFor("!document.querySelector('#main .loading')", 20000, 250);
  await new Promise((r) => setTimeout(r, ms));
}
async function go(hash, ms = 900) {
  await s.eval(`location.hash = "${hash}"`);
  await new Promise((r) => setTimeout(r, 350));
  await settle(ms);
  await s.eval("window.scrollTo(0,0)");
}
async function clickText(text, scope = "#main") {
  return await s.eval(`(() => { const b = Array.from(document.querySelectorAll("${scope} button")).find(x => (x.innerText||"").trim() === "${text}"); if (!b) return false; b.click(); return true; })()`);
}
async function shot(name) {
  await new Promise((r) => setTimeout(r, 250));
  await s.shot(`${OUT}/${name}.png`);
  log.push(name);
  console.log("shot", name);
}
async function full(name, maxH = 4600) {
  const h = await s.eval("document.documentElement.scrollHeight");
  const clipH = Math.min(h, maxH);
  await s.shot(`${OUT}/${name}.png`, { full: true, clip: { x: 0, y: 0, width: 1440, height: clipH } });
  log.push(name);
  console.log("full", name, "docH=" + h, "clip=" + clipH);
}
async function setVal(sel, val) {
  return await s.eval(`(() => { const el = document.querySelector(${JSON.stringify(sel)}); if(!el) return false; el.value = ${JSON.stringify(val)}; el.dispatchEvent(new Event("input", {bubbles:true})); el.dispatchEvent(new Event("change", {bubbles:true})); return true; })()`);
}

try {
  await s.setViewport(1440, 900);
  await s.goto(BASE + "#/overview", 3000);
  await settle(1200);

  // ---- full-page shots of key routes ----
  for (const [name, hash] of [["17_overview_full", "#/overview"], ["18_rankings_full", "#/rankings"], ["19_fund_full", "#/fund/472007"], ["20_quality_full", "#/quality"], ["21_diagnostics_full", "#/diagnostics"], ["22_research_full", "#/research"], ["23_forward_full", "#/forward"], ["24_tracker_full", "#/tracker"], ["25_locked_full", "#/locked"], ["26_report_full", "#/report"], ["27_api_health_full", "#/api-health"]]) {
    await go(hash, 1000);
    await full(name, hash === "#/report" ? 4200 : 4600);
  }

  // ---- compare with 3 codes ----
  await go("#/compare?codes=472007,013492,011961", 1400);
  await shot("28_compare_3funds_desktop");
  await full("29_compare_3funds_full", 3600);

  // ---- rankings interaction states ----
  await go("#/rankings", 1000);
  await clickText("收益精选（10）"); await settle(1000); await shot("30_rankings_board_core10");
  await clickText("长期核心（观察）"); await settle(1000); await shot("31_rankings_board_longterm");
  await clickText("增强观察池（研究）"); await settle(1200); await shot("32_rankings_board_enhanced_watch");
  await clickText("稳健榜"); await settle(900);
  await setVal("#sort", "annual_1y:desc"); await settle(900); await shot("33_rankings_sort_1y");
  await setVal("#sort", "rank:asc"); await settle(700);
  await setVal("#q", "易方达"); await clickText("筛选"); await settle(1000); await shot("34_rankings_search_yifangda");
  await setVal("#q", "zzzzzz"); await clickText("筛选"); await settle(900); await shot("35_rankings_search_empty");
  await setVal("#q", ""); await clickText("筛选"); await settle(700);
  await setVal("#dedupe", ""); await s.eval("(() => { const c=document.querySelector('#dedupe'); c.checked=true; c.dispatchEvent(new Event('change',{bubbles:true})); })()"); await settle(900); await shot("36_rankings_dedupe");

  // ---- fund tabs ----
  await go("#/fund/472007", 1400);
  for (const [tab, name] of [["决策", "37_fund_tab_decision"], ["业绩", "38_fund_tab_performance"], ["净值明细", "39_fund_tab_nav"], ["风险", "40_fund_tab_risk"], ["持仓", "41_fund_tab_holdings"], ["费用", "42_fund_tab_fees"], ["档案", "43_fund_tab_profile"]]) {
    await clickText(tab, "#fund-body"); await settle(1200); await shot(name);
  }
  // expand details (evidence) on decision tab
  await clickText("决策", "#fund-body"); await settle(900);
  const dcount = await s.eval("document.querySelectorAll('#fund-tab-body details').length");
  if (dcount) {
    await s.eval("(() => { const d=document.querySelector('#fund-tab-body details'); d.open=true; d.scrollIntoView({block:'center'}); })()");
    await new Promise((r) => setTimeout(r, 500));
    await shot("44_fund_decision_evidence_expanded");
  }
  console.log("details count on decision tab:", dcount);
  // unknown fund code
  await go("#/fund/999999", 1500);
  await shot("45_fund_unknown_code");

  // ---- diagnostics preview ----
  await go("#/diagnostics", 1000);
  await s.eval("(() => { const c=document.querySelector('.diag-card[data-name=\"family_duplicates.csv\"]'); if(c) c.click(); })()");
  await settle(1500);
  await s.eval("document.getElementById('diag-body').scrollIntoView({block:'start'})");
  await new Promise((r) => setTimeout(r, 400));
  await shot("46_diagnostics_preview_family_dupes");

  // ---- research missing window ----
  await go("#/research", 1200);
  await setVal("#shadow-win", "365"); await settle(1600); await shot("47_research_window365_missing");
  await setVal("#shadow-win", "1095"); await settle(1200);

  // ---- quality / api-health / alerts / locked / tracker filters ----
  await go("#/quality", 1000); await clickText("7 天"); await settle(1200); await shot("48_quality_7d");
  await go("#/api-health", 1000); await clickText("1 天"); await settle(1500); await shot("49_apihealth_1d");
  await go("#/alerts", 900); await clickText("收益精选 10"); await settle(1000); await shot("50_alerts_core10");
  await go("#/locked", 1000);
  await s.eval("(() => { const b=Array.from(document.querySelectorAll('#main button')).find(x=>x.dataset && x.dataset.bucket==='366-730'); if(b) b.click(); })()");
  await settle(1000); await shot("51_locked_bucket_366_730");
  await go("#/tracker", 1000);
  await s.eval("(() => { const c=document.getElementById('trk-exited'); c.checked=true; c.dispatchEvent(new Event('change',{bubbles:true})); })()");
  await settle(1300); await shot("52_tracker_include_exited");

  // ---- global search dropdown ----
  await go("#/overview", 900);
  await setVal("#global-search", "易方达");
  await new Promise((r) => setTimeout(r, 1400));
  await shot("53_global_search_dropdown");
  const sr = await s.eval("JSON.stringify({hidden: document.getElementById('search-results').hidden, items: document.querySelectorAll('#search-results a').length})");
  console.log("search-results", sr);

  // ---- mobile 390x844 ----
  await s.setViewport(390, 844);
  for (const [name, hash] of [["54_overview_mobile", "#/overview"], ["55_rankings_mobile", "#/rankings"], ["56_fund_mobile", "#/fund/472007"], ["57_quality_mobile", "#/quality"], ["58_diagnostics_mobile", "#/diagnostics"], ["59_forward_mobile", "#/forward"]]) {
    await go(hash, 1100);
    await shot(name);
    const m = await s.eval("JSON.stringify({scW: document.documentElement.scrollWidth, inW: innerWidth, overflow: document.documentElement.scrollWidth - innerWidth, navH: (document.getElementById('nav')||{}).offsetHeight || 0, topH: (document.querySelector('.topbar')||{}).offsetHeight||0})");
    console.log("mobile", name, m);
  }
  fs.writeFileSync(TOOLS + "/capture2.json", JSON.stringify({ log, errs }, null, 1));
} finally {
  await s.close();
}
