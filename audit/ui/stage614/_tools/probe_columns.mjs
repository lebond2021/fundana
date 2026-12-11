import { start } from "../../stage612/_tools/cdp.mjs";
const s = await start({ userDataDir: "C:/Users/nick/Documents/fund/fund/audit/ui/stage614/_tools/_profile", port: 9347 });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
await s.setViewport(1440, 900);
await s.goto("http://127.0.0.1:8091/#/rankings", 2600); await sleep(1800);
const out = await s.eval("(() => { const t=document.querySelector('#main table'); const th=[...t.querySelectorAll('thead th')]; const vis=th.filter(x=>x.offsetParent!==null); const tr=t.querySelector('tbody tr'); const td=[...tr.children]; const visTd=td.filter(x=>x.offsetParent!==null); return { th_all: th.length, th_visible: vis.length, th_labels: vis.map(x=>x.textContent.trim()), td_all: td.length, td_visible: visTd.length, td_labels: visTd.map(x=>x.textContent.trim().slice(0,14)), caption: t.caption?t.caption.textContent.trim().slice(0,200):null, toggle: document.querySelector('#col-toggle')?document.querySelector('#col-toggle').textContent.trim():null }; })()");
console.log(JSON.stringify(out, null, 1));
await s.close();
