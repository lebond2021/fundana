
const fs=require('fs'),path=require('path');
const RAW=path.join(__dirname,'_raw');
const rd=f=>JSON.parse(fs.readFileSync(path.join(RAW,f+'.txt'),'utf8'));
const show=(tag)=>{const d=rd(tag).data||{};const it=d.items||[];const keys=new Set();it.forEach(x=>Object.keys(x).forEach(k=>keys.add(k)));
 console.log(tag,'rows',it.length,'keys',JSON.stringify([...keys]),'sample',JSON.stringify(it[0]));};
show('be_213907_nav_p1'); show('x_213907_nav_default'); show('fr_213007_nav_p1'); show('x_213007_nav_default');
// percentage coverage in front size=1000
const it=rd('fr_213007_nav_p1').data.items; const withPct=it.filter(x=>x.percentage!==undefined).length;
console.log('fr_213007_p1_with_percentage',withPct,'of',it.length);
