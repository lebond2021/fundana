import { start } from "./cdp.mjs";
const s = await start({ userDataDir: "C:/Users/nick/Documents/fund/fund/audit/ui/stage612/_tools/profile-c7" });
try{
  await s.setViewport(1440,900);
  await s.goto("http://127.0.0.1:8091/#/overview",3500);
  await s.waitFor("!document.querySelector('#main .loading')",20000,250); await new Promise(r=>setTimeout(r,900));
  console.log(await s.eval(`(() => { const h=document.querySelector('#main .hero'); const m=h.querySelector('.hero-main'); const r=h.getBoundingClientRect(), mr=m.getBoundingClientRect(); const st=h.querySelector('.hero-stats'); return JSON.stringify({heroW:Math.round(r.width), mainW:Math.round(mr.width), statsW:Math.round(st.getBoundingClientRect().width), emptyPct:Math.round(100*(1-mr.width/r.width)), statsCols:getComputedStyle(st).gridTemplateColumns, heroCols:getComputedStyle(h).gridTemplateColumns}); })()`));
  await s.goto("http://127.0.0.1:8091/#/fund/472007",3500);
  await s.waitFor("!document.querySelector('#main .loading')",20000,250); await new Promise(r=>setTimeout(r,900));
  console.log(await s.eval(`(() => { const h=document.querySelector('#main .hero'); const m=h.querySelector('.hero-main'); const r=h.getBoundingClientRect(), mr=m.getBoundingClientRect(); return JSON.stringify({heroW:Math.round(r.width), mainW:Math.round(mr.width), emptyPct:Math.round(100*(1-mr.width/r.width)), heroCols:getComputedStyle(h).gridTemplateColumns}); })()`));
} finally { await s.close(); }
