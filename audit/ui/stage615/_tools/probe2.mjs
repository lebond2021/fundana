import { start } from "../../stage612/_tools/cdp.mjs";
import fs from "node:fs";
const OUT = "C:/Users/nick/Documents/fund/fund/audit/ui/stage615/deployed";
const DL = "C:/Users/nick/Documents/fund/fund/audit/ui/stage615/downloads";
fs.mkdirSync(DL,{recursive:true});
const s = await start({ userDataDir: "C:/Users/nick/Documents/fund/fund/audit/ui/stage615/_tools/profile615", port: 9354 });
const sleep=(ms)=>new Promise(r=>setTimeout(r,ms));
const facts={};
try{
  await s.send("Page.setDownloadBehavior",{behavior:"allow",downloadPath:DL});
  await s.setViewport(1440,900);
  await s.goto("http://127.0.0.1:8091/#/compare?codes=472007,007616,007227",4000);
  await sleep(3500);
  facts.compare = await s.eval("(() => { const b=document.getElementById('cmp-body'); const t=(b&&b.innerText||''); return {has_body:!!b, tables:b?b.querySelectorAll('table').length:0, rows:b?b.querySelectorAll('tr').length:0, head:t.split(String.fromCharCode(10)).slice(0,12)}; })()");
  await s.shot(OUT+"/j5_compare_3.png");
  await s.goto("http://127.0.0.1:8091/#/rankings?board=bond_stable",3500);
  await sleep(2000);
  await s.eval("(() => { window.location='/api/v1/rankings?board=bond_stable&fmt=csv'; return 'go'; })()");
  await sleep(5000);
  facts.download = fs.readdirSync(DL);
  if (facts.download.length) { const f=DL+"/"+facts.download[0]; facts.bytes=fs.statSync(f).size; facts.head=fs.readFileSync(f,'utf8').slice(0,300); }
}catch(e){ facts.error=e.message; }
fs.writeFileSync("C:/Users/nick/Documents/fund/fund/audit/ui/stage615/_tools/probe2_facts.json", JSON.stringify(facts,null,2));
console.log(JSON.stringify(facts).slice(0,1500));
process.exit(0);
