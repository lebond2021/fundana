import { start } from "./cdp.mjs";
const TOOLS="C:/Users/nick/Documents/fund/fund/audit/ui/stage612/_tools";
const s = await start({ userDataDir: TOOLS + "/profile-c6" });
const out={};
try{
  await s.setViewport(390,844);
  for (const h of ["#/overview","#/database","#/compare","#/rankings"]) {
    await s.goto("http://127.0.0.1:8091/"+h, 3500);
    await s.waitFor("!document.querySelector('#main .loading')",20000,250); await new Promise(r=>setTimeout(r,800));
    out[h]= await s.eval("JSON.stringify({inW:innerWidth,scW:document.documentElement.scrollWidth,bodyW:document.body.scrollWidth,meta:(document.querySelector('meta[name=viewport]')||{}).content})");
  }
  await s.goto("http://127.0.0.1:8091/#/overview",3500); await s.waitFor("!document.querySelector('#main .loading')",20000,250); await new Promise(r=>setTimeout(r,800));
  out.hero = await s.eval(`(() => { const h=document.querySelector('#main .hero'); const m=h.querySelector('.hero-main'); const r=h.getBoundingClientRect(); return JSON.stringify({heroW:Math.round(r.width), mainW:Math.round(m.getBoundingClientRect().width), emptyPct:Math.round(100*(1-m.getBoundingClientRect().width/r.width))}); })()`);
  console.log(JSON.stringify(out,null,1));
} finally { await s.close(); }
