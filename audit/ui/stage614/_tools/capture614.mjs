import { start } from "../../stage612/_tools/cdp.mjs";
import fs from "node:fs";
const BASE = "http://127.0.0.1:8091/";
const OUT = "C:/Users/nick/Documents/fund/fund/audit/ui/stage614/deployed";
const TOOLS = "C:/Users/nick/Documents/fund/fund/audit/ui/stage614/_tools";
fs.mkdirSync(OUT, { recursive: true });
const s = await start({ userDataDir: TOOLS + "/_profile", port: 9345 });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const settle = async (ms) => {
  try { await s.waitFor("!document.querySelector('#main .loading')", 20000, 250); } catch (e) {}
  await sleep(ms || 1200);
};
const facts = { captured_at: new Date().toISOString(), base: BASE, shots: [] };
const grab = async (name, w, h) => {
  const info = await s.eval("(() => { const t=document.querySelector('#main table'); const th=t?[...t.querySelectorAll('thead th')].map(x=>x.textContent.trim()):[]; const r1=t&&t.querySelector('tbody tr'); const cells=r1?[...r1.children].map(x=>x.textContent.trim()):[]; const tb=t?Math.round(t.getBoundingClientRect().top):null; const fr=r1?Math.round(r1.getBoundingClientRect().top):null; const btn=document.querySelector('#col-toggle'); return { thead: th, first_row: cells, table_top: tb, first_row_top: fr, viewport: [window.innerWidth, window.innerHeight], toggle: btn?btn.textContent.trim():null, caption: (t&&t.caption?t.caption.textContent.trim():'').slice(0,400) }; })()");
  await s.shot(OUT + "/" + name + ".png");
  facts.shots.push({ name, width: w, height: h, ...info });
};
try {
  await s.setViewport(1440, 900);
  await s.goto(BASE + "#/overview", 3500); await settle(1500);
  await grab("s614_overview_desktop", 1440, 900);
  await s.goto(BASE + "#/rankings", 3000); await settle(1800);
  await grab("s614_rankings_core_desktop", 1440, 900);
  await s.eval("(() => { const b=document.querySelector('#col-toggle'); if(b) b.click(); return 1; })()");
  await settle(900);
  await grab("s614_rankings_all_desktop", 1440, 900);
  await s.goto(BASE + "#/fund/472007", 3000); await settle(1600);
  await grab("s614_fund_472007_desktop", 1440, 900);
  await s.goto(BASE + "#/quality", 3000); await settle(1600);
  await grab("s614_quality_desktop", 1440, 900);
  await s.setViewport(390, 844);
  await s.goto(BASE + "#/rankings", 2500); await settle(1600);
  await grab("s614_rankings_core_mobile", 390, 844);
  facts.ok = true;
} catch (e) {
  facts.error = String(e).slice(0, 400);
} finally {
  fs.writeFileSync(TOOLS + "/capture_facts.json", JSON.stringify(facts, null, 1));
  await s.close();
}
console.log(JSON.stringify({ ok: facts.ok, error: facts.error, n: facts.shots.length }));
