
import json, statistics as st
d=json.load(open('audit/2026-12-api-audit/stage611/refcalc611.json',encoding='utf-8'))
rows=d['rows']; rf=float(d.get('rf') or 0)
def g(r,s,k):
    v=(r.get(s) or {}).get(k); return None if v is None else float(v)
cal=[abs(float(r['diff']['calmar'])) for r in rows if r.get('diff',{}).get('calmar') is not None]
print('calmar diff n', len(cal))
nvol=[];nann=[];res=[]
for r in rows:
    a1,v1,s1=g(r,'ref','annual_dec'),g(r,'ref','vol_dec'),g(r,'ref','sharpe')
    a2,v2,s2=g(r,'prod','annual_dec'),g(r,'prod','vol_dec'),g(r,'prod','sharpe')
    if None in (a1,v1,s1,a2,v2,s2) or v1<=0 or v2<=0: continue
    dS=s2-s1
    from_vol=-s1*((v2-v1)/v1)
    from_ann=(a2-a1)/v1
    nvol.append(abs(from_vol)); nann.append(abs(from_ann)); res.append(abs(dS-from_vol-from_ann))
print('n decomp', len(nvol))
print('median|dS| %.4f  median|vol-part| %.4f  median|ann-part| %.4f  median|resid| %.4f'%(st.median([abs(g(r,'prod','sharpe')-g(r,'ref','sharpe')) for r in rows if g(r,'prod','sharpe') is not None and g(r,'ref','sharpe') is not None]), st.median(nvol), st.median(nann), st.median(res)))
print('share vol-part>ann-part', sum(1 for a,b in zip(nvol,nann) if a>b), '/', len(nvol))
