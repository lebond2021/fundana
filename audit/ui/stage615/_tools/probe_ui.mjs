import { start } from "../../stage612/_tools/cdp.mjs";
const s = await start({ userDataDir: "C:/Users/nick/Documents/fund/fund/audit/ui/stage615/_tools/profile615", port: 9352 });
const sleep=(ms)=>new Promise(r=>setTimeout(r,ms));
try{
  await s.setViewport(1440,900);
  await s.goto("http://127.0.0.1:8091/#/rankings?board=bond_stable",4000);
  await sleep(2500);
  const info = await s.eval("(() => { const tr=document.querySelector('#main table tbody tr'); const a=[...document.querySelectorAll('#main a')].slice(0,6).map(x=>x.getAttribute('href')); return {rowhtml:(tr?tr.innerHTML:'').slice(0,700), anchors:a, count:document.querySelectorAll('#main a').length}; })()");
  console.log(JSON.stringify(info).slice(0,1500));
  const f = await s.eval("(() => { const q=document.getElementById('q'); if(!q) return 'noq'; q.focus(); q.value='007'; q.dispatchEvent(new Event('input',{bubbles:true})); q.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true})); return {v:q.value, tag:q.tagName, cls:q.className}; })()");
  await sleep(2500);
  const after = await s.eval("(() => ({rows:document.querySelectorAll('#main table tbody tr').length, first:(document.querySelector('#main table tbody tr')||{}).innerText||'', hash:location.hash}))()");
  console.log(JSON.stringify(f), JSON.stringify(after).slice(0,600));
}catch(e){ console.log('ERR', e.message); }
await s.close?.();
