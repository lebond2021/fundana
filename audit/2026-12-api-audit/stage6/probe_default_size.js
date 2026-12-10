
const fs=require('fs'),path=require('path');
const RAW=path.join(__dirname,'_raw');
const UA='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36';
const log=[];
async function get(url,tag){const t0=Date.now();const res=await fetch(url,{headers:{'User-Agent':UA,'Referer':'https://danjuanapp.com/'}});const b=await res.text();fs.writeFileSync(path.join(RAW,tag+'.txt'),b,'utf8');const j=JSON.parse(b);const d=j.data||{};const rec={tag,url,status:res.status,bytes:b.length,ms:Date.now()-t0,items:(d.items||[]).length,total_items:d.total_items,total_pages:d.total_pages,size:d.size,first:(d.items||[])[0],last:(d.items||[]).slice(-1)[0]};log.push(rec);console.log(JSON.stringify(rec));}
(async()=>{
 await get('https://danjuanapp.com/djapi/fund/nav/history/213907?page=1','x_213907_nav_default');
 await new Promise(r=>setTimeout(r,250));
 await get('https://danjuanapp.com/djapi/fund/nav/history/213007?page=1','x_213007_nav_default');
 fs.writeFileSync(path.join(__dirname,'_requests_extra.json'),JSON.stringify(log,null,1),'utf8');
})();
