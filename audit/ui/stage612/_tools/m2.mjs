import { start } from "./cdp.mjs";
const s = await start({ userDataDir: "C:/Users/nick/Documents/fund/fund/audit/ui/stage612/_tools/profile-c5" });
const out={};
try{
  await s.setViewport(1440,900);
  await s.goto("http://127.0.0.1:8091/#/api-health",3500);
  await s.waitFor("!document.querySelector('#main .loading')",20000,250); await new Promise(r=>setTimeout(r,1200));
  out.rows = await s.eval(`(() => {
    const tr = Array.from(document.querySelectorAll('#main tbody tr')).find(t=>/em_status_snapshot/.test(t.innerText));
    if(!tr) return null;
    const tds = Array.from(tr.querySelectorAll('td'));
    return tds.slice(0,5).map(td => { const r=td.getBoundingClientRect(); const range=document.createRange(); range.selectNodeContents(td); const rr=range.getBoundingClientRect(); return {w: Math.round(r.width), right: Math.round(r.right), textRight: Math.round(rr.right), textW: Math.round(rr.width)}; });
  })()`);
  console.log(JSON.stringify(out));
} finally { await s.close(); }
