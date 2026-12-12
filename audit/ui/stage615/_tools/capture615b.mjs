import { start } from "../../stage612/_tools/cdp.mjs";
import fs from "node:fs";
const BASE = "http://127.0.0.1:8091/";
const ROOT = "C:/Users/nick/Documents/fund/fund/audit/ui/stage615";
const OUT = ROOT + "/deployed";
const TOOLS = ROOT + "/_tools";
const DL = ROOT + "/downloads";
for (const d of [OUT, DL]) fs.mkdirSync(d, { recursive: true });
const s = await start({ userDataDir: TOOLS + "/profile615", port: 9353 });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const settle = async (ms = 900) => { try { await s.waitFor("!document.querySelector('#main .loading')", 20000, 250); } catch (e) {} await sleep(ms); };
const facts = { captured_at: new Date().toISOString(), base: BASE, journeys: {} };
const rowsInfo = "(() => { const th=[...document.querySelectorAll('#main table thead th')].map(t=>t.textContent.trim()); const i=th.findIndex(t=>t.indexOf('可申购')>=0); const trs=[...document.querySelectorAll('#main table tbody tr')]; return {head:th, buyable_idx:i, rows:trs.length, first_codes:trs.slice(0,5).map(tr=>tr.getAttribute('data-code')||(tr.querySelector('td[data-col=code]')||{}).textContent||''), buyable_cells:i<0?[]:trs.slice(0,5).map(tr=>((tr.children[i]||{}).textContent||'').trim()), has_cmp:document.querySelectorAll('#main input.cmp').length, has_star:document.querySelectorAll('#main button.star').length}; })()";
try {
  await s.send("Page.setDownloadBehavior", { behavior: "allow", downloadPath: DL });
  await s.setViewport(1440, 900);

  await s.goto(BASE + "#/rankings?board=bond_stable", 4000); await settle(2000);
  facts.journeys.J1_rankings = await s.eval(rowsInfo);
  await s.shot(OUT + "/j1_rankings_desktop.png");

  await s.goto(BASE + "#/rankings?board=bond_stable&q=007", 3500); await settle(2200);
  facts.journeys.J2_filter = await s.eval(rowsInfo);
  facts.journeys.J2_filter.q = await s.eval("(document.getElementById('q')||{}).value");
  await s.shot(OUT + "/j2_rankings_filter_007.png");

  await s.goto(BASE + "#/fund/472007", 3500); await settle(2400);
  facts.journeys.J3_detail = await s.eval("(() => { const m=document.getElementById('main'); const txt=(m&&m.innerText||''); return {hash:location.hash, title:(m&&m.innerText||'').split(String.fromCharCode(10)).slice(0,6), has_holdings_word:txt.indexOf('债券持仓')>=0, tabs:[...document.querySelectorAll('#main .tab')].map(t=>t.textContent.trim())}; })()");
  await s.shot(OUT + "/j3_fund_detail_overview.png");

  await s.goto(BASE + "#/fund/472007?tab=holdings", 3500); await settle(2600);
  facts.journeys.J4_holdings = await s.eval("(() => { const m=document.getElementById('main'); const t=(m&&m.innerText||''); const i=t.indexOf('债券持仓'); return {hash:location.hash, snippet:t.slice(i, i+700), has_meta:t.indexOf('2026Q3')>=0}; })()");
  await s.shot(OUT + "/j4_fund_detail_holdings.png");

  await s.goto(BASE + "#/rankings?board=bond_stable", 3500); await settle(2000);
  facts.journeys.J5_compare = await s.eval("(() => { const cbs=[...document.querySelectorAll('#main input.cmp')].slice(0,3); cbs.forEach(c=>c.click()); const bar=(document.getElementById('cmp-bar')||{}).textContent||''; if(typeof goCompare==='function') goCompare(); return {picked:cbs.length, bar:bar}; })()");
  await settle(2600);
  facts.journeys.J5_compare_hash = await s.eval("location.hash");
  facts.journeys.J5_compare_cols = await s.eval("(() => { const t=document.querySelectorAll('#main table thead th'); return [t.length, [...t].slice(0,8).map(x=>x.textContent.trim())]; })()");
  await s.shot(OUT + "/j5_compare_3.png");

  await s.goto(BASE + "#/rankings?board=bond_stable", 3500); await settle(1800);
  facts.journeys.J6_star = await s.eval("(() => { const b=document.querySelector('#main button.star'); if(!b) return 'nostar'; const code=b.getAttribute('onclick')||''; b.click(); return {clicked:code, pressed:b.getAttribute('aria-pressed')}; })()");
  await s.goto(BASE + "#/watchlist", 3000); await settle(2400);
  facts.journeys.J6_watchlist = await s.eval("(() => { const m=document.getElementById('main'); const t=(m&&m.innerText||''); return {hash:location.hash, rows:document.querySelectorAll('#main table tbody tr').length, head:t.split(String.fromCharCode(10)).slice(0,8)}; })()");
  await s.shot(OUT + "/j6_watchlist.png");

  await s.goto(BASE + "#/rankings?board=bond_stable", 3500); await settle(1800);
  await s.eval("(() => { if(typeof exportRankingsCsv==='function') { exportRankingsCsv(); return 'called'; } return 'missing'; })()");
  await sleep(3000);
  facts.journeys.J7_download = fs.readdirSync(DL);

  await s.setViewport(390, 844);
  await s.goto(BASE + "#/rankings?board=bond_stable", 3500); await settle(2200);
  facts.journeys.J8_mobile = await s.eval("(() => ({vw:innerWidth, rows:document.querySelectorAll('#main table tbody tr').length, docW:document.documentElement.scrollWidth, overflow:document.documentElement.scrollWidth>innerWidth+2}))()");
  await s.shot(OUT + "/j8_mobile_390.png");
  facts.ok = !facts.journeys.J2_open_error;
} catch (e) {
  facts.error = e && e.message ? e.message : String(e);
}
fs.writeFileSync(TOOLS + "/capture615_facts.json", JSON.stringify(facts, null, 2));
console.log(JSON.stringify(facts).slice(0, 3000));
process.exit(0);
