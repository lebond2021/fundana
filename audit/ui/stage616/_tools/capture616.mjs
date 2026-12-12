import { start } from "../../stage612/_tools/cdp.mjs";
import fs from "node:fs";

const BASE = "http://127.0.0.1:8091/";
const ROOT = "C:/Users/nick/Documents/fund/fund/audit/ui/stage616";
const OUT = ROOT + "/deployed";
const TOOLS = ROOT + "/_tools";
const DL = ROOT + "/downloads";
fs.mkdirSync(OUT, { recursive: true });
fs.mkdirSync(DL, { recursive: true });

const s = await start({ userDataDir: TOOLS + "/profile616", port: 9361 });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const settle = async (ms = 800) => {
  try { await s.waitFor("!document.querySelector('#main .loading')", 25000, 250); } catch (e) {}
  await sleep(ms);
};
const shots = [];
const shot = async (name, route, note) => {
  const p = OUT + "/" + name + ".png";
  await s.shot(p);
  shots.push({ file: name + ".png", route, note, viewport: await s.eval("[innerWidth, innerHeight]") });
};
const facts = { captured_at: new Date().toISOString(), base: BASE, journeys: {}, shots };
try {
  await s.send("Page.setDownloadBehavior", { behavior: "allow", downloadPath: DL });
  await s.setViewport(1440, 900);

  await s.goto(BASE + "#/overview", 3500);
  await settle(1500);
  facts.journeys.overview = await s.eval("(() => ({hash: location.hash, text: (document.querySelector('#main')||{}).innerText ? document.querySelector('#main').innerText.slice(0, 600) : ''}))()");
  await shot("j01_overview", "#/overview", "概览：发布冻结与覆盖状态栏");

  await s.goto(BASE + "#/rankings?board=bond_stable", 3500);
  await settle(1800);
  facts.journeys.rankings = await s.eval("(() => { const th=[...document.querySelectorAll('#main table thead th')].map(t=>t.textContent.trim()); const i=th.findIndex(t=>t.indexOf('可申购')>=0); const rows=[...document.querySelectorAll('#main table tbody tr')]; return {head:th.slice(0,16), cols:th.length, buyable_idx:i, rows:rows.length, cmp:document.querySelectorAll('#main table tbody input.cmp').length, star:document.querySelectorAll('#main table tbody button.star').length, first:(rows[0]||{}).innerText}; })()");
  await shot("j02_rankings_stable", "#/rankings?board=bond_stable", "稳健榜：可申购列与对比/星标入口");

  await s.eval("(() => { const q=document.getElementById('q'); q.value='007'; q.dispatchEvent(new Event('input',{bubbles:true})); const b=[...document.querySelectorAll('button')].find(x=>/筛选/.test(x.textContent||'')); if(b) b.click(); return q.value; })()");
  await settle(2200);
  facts.journeys.filter = await s.eval("(() => ({q:(document.getElementById('q')||{}).value, rows:document.querySelectorAll('#main table tbody tr').length, hash:location.hash}))()");
  await shot("j03_rankings_filter_007", "#/rankings?board=bond_stable&q=007", "筛选 007：只保留命中基金");

  await s.goto(BASE + "#/fund/472007", 3500);
  await settle(2400);
  facts.journeys.detail_overview = await s.eval("(() => ({hash: location.hash, tabs: [...document.querySelectorAll('#main .tab, #main [role=tab], #main button')].map(x=>x.textContent.trim()).filter(x=>x && x.length<8).slice(0,12)}))()");
  await shot("j04_fund_472007_overview", "#/fund/472007", "472007 详情：概览与关键指标");

  facts.journeys.detail_holdings = await s.eval("(() => { const t=[...document.querySelectorAll('#main section, #main .card, #main table')].map(e=>e.innerText||'').filter(x=>x.indexOf('债券持仓')>=0); return (t[0]||'').slice(0, 900); })()");
  const clickedHoldings = await s.eval("(() => { const b=[...document.querySelectorAll('#main .tab, #main nav a, #main button')].find(x=>/持仓/.test(x.textContent||'')); if(b){b.click(); return true;} return false; })()");
  await settle(2000);
  facts.journeys.detail_holdings_clicked = clickedHoldings;
  await shot("j05_fund_472007_holdings", "#/fund/472007", "472007 债券持仓：单一报告期 5 行 / 44.75%");

  await s.goto(BASE + "#/rankings?board=bond_stable", 3200);
  await settle(1800);
  facts.journeys.compare_pick = await s.eval("(() => { const cbs=[...document.querySelectorAll('#main table tbody input.cmp')].slice(0,2); cbs.forEach(c=>c.click()); return cbs.length; })()");
  await settle(1800);
  facts.journeys.compare_bar = await s.eval("((document.getElementById('cmp-bar')||{}).innerText||'')");
  await shot("j06_compare_bar_two", "#/rankings?board=bond_stable", "勾选两只：对比条");
  await s.eval("(() => { const b=[...document.querySelectorAll('#cmp-bar button')].find(x=>/去对比/.test(x.textContent||'')); if(b) b.click(); })()");
  await settle(2400);
  facts.journeys.compare_two = await s.eval("(() => ({hash: location.hash, tables: document.querySelectorAll('#main table').length, rows: document.querySelectorAll('#main table tr').length}))()");
  await shot("j07_compare_two", "#/compare", "两只基金对比");
  await s.goto(BASE + "#/rankings?board=bond_stable", 3200);
  await settle(1800);
  await s.eval("(() => { const cbs=[...document.querySelectorAll('#main table tbody input.cmp')].filter(c=>!c.checked); if(cbs[0]) cbs[0].click(); return true; })()");
  await settle(1600);
  await s.eval("(() => { const b=[...document.querySelectorAll('#cmp-bar button')].find(x=>/去对比/.test(x.textContent||'')); if(b) b.click(); })()");
  await settle(2400);
  facts.journeys.compare_three = await s.eval("(() => ({hash: location.hash, tables: document.querySelectorAll('#main table').length, rows: document.querySelectorAll('#main table tr').length}))()");
  await shot("j08_compare_three", "#/compare", "三只基金对比（上限 3）");

  await s.goto(BASE + "#/rankings?board=bond_stable", 3200);
  await settle(1800);
  const starred = await s.eval("(() => { const b=document.querySelector('#main table tbody button.star'); if(!b) return null; const tr=b.closest('tr'); const cells=[...tr.children].map(c=>c.textContent.trim()); const code=cells.find(x=>/^[0-9]{6}$/.test(x)); b.click(); return code; })()");
  await sleep(1500);
  await s.goto(BASE + "#/watchlist", 2600);
  await settle(2000);
  facts.journeys.watchlist = await s.eval("(() => ({text: (document.querySelector('#main')||{}).innerText ? document.querySelector('#main').innerText.slice(0,500) : ''}))()");
  facts.journeys.starred_code = starred;
  await shot("j09_watchlist", "#/watchlist", "自选：星标后进入自选页");

  await s.goto(BASE + "#/rankings?board=bond_stable", 2600);
  await settle(1600);
  facts.journeys.csv = await s.eval("(() => { try { exportRankingsCsv(); return 'called'; } catch(e) { return 'err:'+e; } })()");
  await sleep(4000);
  facts.journeys.csv_files = fs.readdirSync(DL).map((f) => ({ name: f, bytes: fs.statSync(DL + "/" + f).size }));
  await shot("j10_rankings_csv", "#/rankings?board=bond_stable", "榜单 CSV 导出入口");

  await s.goto(BASE + "#/forward", 3200);
  await settle(2200);
  facts.journeys.forward = await s.eval("(() => ({text: (document.querySelector('#main')||{}).innerText ? document.querySelector('#main').innerText.slice(0,700) : ''}))()");
  await shot("j11_forward", "#/forward", "前瞻跟踪：真实后续净值评价");

  await s.goto(BASE + "#/quality", 3200);
  await settle(2200);
  facts.journeys.quality = await s.eval("(() => ({text: (document.querySelector('#main')||{}).innerText ? document.querySelector('#main').innerText.slice(0,600) : ''}))()");
  await shot("j12_quality", "#/quality", "数据质量视图");

  await s.goto(BASE + "#/api-health", 3200);
  await settle(2200);
  facts.journeys.api_health = await s.eval("(() => ({text: (document.querySelector('#main')||{}).innerText ? document.querySelector('#main').innerText.slice(0,900) : ''}))()");
  await shot("j13_api_health", "#/api-health", "接口健康与覆盖证据");
  facts.journeys.api_health_json = await s.eval("(async () => (await (await fetch('/api/v1/health')).json()))()");

  await s.setViewport(390, 844);
  await s.goto(BASE + "#/rankings?board=bond_stable", 3200);
  await settle(2200);
  facts.journeys.mobile = await s.eval("(() => ({w: innerWidth, scroll: document.documentElement.scrollWidth, rows: document.querySelectorAll('#main table tbody tr').length}))()");
  await shot("j14_rankings_mobile_390", "#/rankings?board=bond_stable", "移动端 390×844");

  facts.ok = true;
} catch (e) {
  facts.error = String(e).slice(0, 500);
} finally {
  fs.writeFileSync(TOOLS + "/capture616_facts.json", JSON.stringify(facts, null, 1));
  await s.close();
}
console.log(JSON.stringify({ ok: facts.ok, error: facts.error, shots: shots.length }));
