import { start } from "../../stage612/_tools/cdp.mjs";
import fs from "node:fs";
const BASE = "http://127.0.0.1:8091/";
const TOOLS = "C:/Users/nick/Documents/fund/fund/audit/ui/stage614/_tools";
const s = await start({ userDataDir: TOOLS + "/_profile", port: 9348 });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const ROUTES = ["overview","rankings","tracker","research","watchlist","compare","locked","forward","report","diagnostics","quality","alerts","api-health","runs","database"];
const out = { captured_at: new Date().toISOString(), routes: [] };
try {
  await s.setViewport(1440, 900);
  for (const r of ROUTES) {
    await s.eval("(() => { try { performance.clearResourceTimings(); } catch (e) {} return 1; })()");
    await s.goto(BASE + "#/" + r, 2400);
    await sleep(1800);
    const info = await s.eval("(() => { const m=document.querySelector('#main'); const res=performance.getEntriesByType('resource').map(e=>e.name).filter(n=>n.indexOf('/api/')>=0).map(n=>n.replace(location.origin,'')); const links=[...m.querySelectorAll('a[href^=\"#/\"]')].map(a=>a.getAttribute('href')); const btns=[...m.querySelectorAll('button')].map(b=>b.textContent.trim()).filter(Boolean); const inputs=[...m.querySelectorAll('input,select,textarea')].map(i=>i.id||i.name||i.type); return { api: [...new Set(res)], links: [...new Set(links)].slice(0,12), buttons: [...new Set(btns)].slice(0,14), inputs: [...new Set(inputs)].slice(0,10), h1: (m.querySelector('h1')||{}).textContent||'', tables: m.querySelectorAll('table').length, text_len: m.innerText.length }; })()");
    out.routes.push({ route: r, ...info });
  }
  out.ok = true;
} catch (e) { out.error = String(e).slice(0, 300); }
finally { fs.writeFileSync(TOOLS + "/route_facts.json", JSON.stringify(out, null, 1)); await s.close(); }
console.log(JSON.stringify({ ok: out.ok, error: out.error, n: out.routes.length }));
