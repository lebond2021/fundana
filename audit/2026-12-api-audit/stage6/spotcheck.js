
const fs=require('fs'),path=require('path');
const RAW=path.join(__dirname,'_raw');
const rd=f=>JSON.parse(fs.readFileSync(path.join(RAW,f+'.txt'),'utf8'));
const dates=['2024-11-06','2025-01-02','2025-06-30','2026-12-07','2026-12-08'];
const db={ '213007':[1.4006,1.4251,1.4102,1.4481,1.4482], '000107':[1.278,1.288,1.306,1.323,1.329],
 '001001':[1.3693,1.3927,1.4096,1.4346,1.4377], '050011':[3.1266,3.0967,3.3612,3.4163,3.456],
 '040009':[1.1615,1.1778,1.1633,1.1294,1.1302]};
for(const [fr,vals] of Object.entries(db)){
  const it=(rd('fr_'+fr+'_nav_p1').data||{}).items||[];
  const m=new Map(it.map(x=>[x.date,x]));
  const rows=dates.map((d,i)=>{const x=m.get(d);return {date:d,db:vals[i],dj:x?Number(x.nav):null,match:x?Math.abs(Number(x.nav)-vals[i])<1e-9:null};});
  console.log(fr, JSON.stringify(rows));
}
// duplicate dates within backend 508
const be=(rd('be_213907_nav_p1').data||{}).items||[];
const ds=be.map(x=>x.date);
console.log('BE_DUP_DATES', ds.length-new Set(ds).size, 'SORTED_DESC', ds.every((d,i)=>i===0||d<ds[i-1]));
console.log('BE_YEAR_COUNTS', JSON.stringify(ds.reduce((a,d)=>{const y=d.slice(0,4);a[y]=(a[y]||0)+1;return a;},{})));
