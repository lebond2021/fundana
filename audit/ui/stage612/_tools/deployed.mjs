import { start } from "./cdp.mjs";
import fs from "node:fs";
const BASE = "http://127.0.0.1:8091/";
const OUT = "C:/Users/nick/Documents/fund/fund/audit/ui/stage612/deployed";
const TOOLS = "C:/Users/nick/Documents/fund/fund/audit/ui/stage612/_tools";
const s = await start({ userDataDir: TOOLS + "/profile-dep", port: 9333 });
const facts = {};
const settle = async (ms=900) => { await s.waitFor("!document.querySelector('#main .loading')", 20000, 250); await new Promise(r=>setTimeout(r,ms)); };
const go = async (hash, ms=1200) => { await s.eval('location.hash="'+hash+'"'); await new Promise(r=>setTimeout(r,400)); await settle(ms); await s.eval("window.scrollTo(0,0)"); };
try {
  await s.setViewport(1440, 900);
  await s.goto(BASE + "#/overview", 3500);
  await settle(1600);
  await s.shot(OUT + "/dep_overview_desktop.png");
  facts.overviewSub = await s.eval("(document.querySelector('#main .sub')||{}).innerText||''");
  facts.overviewCoverageHtml = await s.eval("(() => { const e=document.querySelector('#main .sub .cov, #main .sub'); return e? e.innerHTML.slice(0,600):''; })()");
  facts.coverageStatusApi = await s.eval("fetch('/api/v1/coverage/status').then(r=>r.json()).then(j=>JSON.stringify(j.data).slice(0,400))");

  await go("#/rankings", 1600);
  await s.shot(OUT + "/dep_rankings_desktop.png");
  await go("#/fund/472007", 1600);
  await s.shot(OUT + "/dep_fund_472007_desktop.png");
  await go("#/fund/999999", 1600);
  await s.shot(OUT + "/dep_fund_999999_desktop.png");
  facts.fund999999 = await s.eval("document.querySelector('#main').innerText.replace(/\\n+/g,' | ').slice(0,300)");
  await go("#/research", 1600);
  await s.shot(OUT + "/dep_research_desktop.png");
  facts.researchText = await s.eval("document.querySelector('#main').innerText.replace(/\\n+/g,' | ').slice(0,700)");
  await go("#/tracker", 1400);
  await s.shot(OUT + "/dep_tracker_desktop.png");
  facts.trackerSub = await s.eval("document.querySelector('#main .sub').innerText.slice(0,240)");

  await s.setViewport(390, 844);
  await s.goto(BASE + "#/overview", 3000);
  await settle(1600);
  facts.mobileOverview = await s.eval("(() => ({inW: innerWidth, scW: document.documentElement.scrollWidth, vv: visualViewport && visualViewport.scale}))()");
  await s.shot(OUT + "/dep_overview_mobile.png");
  await go("#/rankings", 1600);
  facts.mobileRankings = await s.eval("(() => ({scW: document.documentElement.scrollWidth}))()");
  await s.shot(OUT + "/dep_rankings_mobile.png");
  await go("#/fund/472007", 1600);
  facts.mobileFund = await s.eval("(() => ({scW: document.documentElement.scrollWidth}))()");
  await s.shot(OUT + "/dep_fund_472007_mobile.png");
  await go("#/fund/999999", 1600);
  await s.shot(OUT + "/dep_fund_999999_mobile.png");
  console.log(JSON.stringify(facts, null, 1));
  fs.writeFileSync(TOOLS + "/deployed_facts.json", JSON.stringify(facts, null, 1));
} finally { await s.close(); }
