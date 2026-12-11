import { start } from "../../stage612/_tools/cdp.mjs";
import fs from "node:fs";
const BASE = "http://127.0.0.1:8091/";
const OUT = "C:/Users/nick/Documents/fund/fund/audit/ui/stage613/deployed";
const TOOLS = "C:/Users/nick/Documents/fund/fund/audit/ui/stage613/_tools";
const s = await start({ userDataDir: TOOLS + "/profile-dep613", port: 9341 });
const settle = async (ms = 700) => {
  try { await s.waitFor("!document.querySelector('#main .loading')", 20000, 250); } catch (e) {}
  await new Promise((r) => setTimeout(r, ms));
};
const facts = { captured_at: new Date().toISOString() };
try {
  await s.setViewport(1440, 900);
  await s.goto(BASE + "#/rankings", 3500);
  await settle(1800);
  facts.rankings_sub = await s.eval("((document.querySelector('#main .sub')||{}).innerText||'').slice(0,200)");
  facts.buyable_column = await s.eval("(() => { const th=[...document.querySelectorAll('#main table thead th')].map(t=>t.textContent.trim()); const i=th.findIndex(t=>t.indexOf('\u53ef\u7533\u8d2d')>=0); if(i<0) return {found:false, th:th}; const cells=[...document.querySelectorAll('#main table tbody tr')].slice(0,5).map(tr=>tr.children[i]&&tr.children[i].textContent.trim()); return {found:true, idx:i, cells:cells}; })()");
  await s.shot(OUT + "/dep613_rankings_desktop.png");
  await s.setViewport(390, 844);
  await s.goto(BASE + "#/rankings", 2500);
  await settle(1400);
  await s.shot(OUT + "/dep613_rankings_mobile.png");
  facts.ok = true;
} catch (e) {
  facts.error = String(e).slice(0, 300);
} finally {
  fs.writeFileSync(TOOLS + "/recapture_facts.json", JSON.stringify(facts, null, 1));
  await s.close();
}
console.log(JSON.stringify(facts));
