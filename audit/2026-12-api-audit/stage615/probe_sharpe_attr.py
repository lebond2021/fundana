
import json, statistics as st
d=json.load(open('audit/2026-12-api-audit/stage611/refcalc611.json',encoding='utf-8'))
rows=d['rows']
def col(k, side):
    out=[]
    for r in rows:
        v=(r.get(side) or {}).get(k)
        if v is not None: out.append(float(v))
    return out
print('n rows', len(rows))
sh=[abs(float(r['diff']['sharpe'])) for r in rows if r.get('diff',{}).get('sharpe') is not None]
vol=[float(r['ref']['vol_dec']) for r in rows if (r.get('ref') or {}).get('vol_dec') is not None]
print('n sharpe diff', len(sh), 'median|dS|=%.6f'%st.median(sh))
print('n vol', len(vol), 'median vol=%.8f'%st.median(vol))
prod=[abs(float(r['diff']['sharpe']))*float(r['ref']['vol_dec']) for r in rows
      if r.get('diff',{}).get('sharpe') is not None and (r.get('ref') or {}).get('vol_dec')]
print('n prod', len(prod), 'median(prod)=%.8f'%st.median(prod), 'mean prod=%.8f'%st.fmean(prod))
print('median*dmedian=%.8f'%(st.median(sh)*st.median(vol)))
ann=[abs(float(r['diff']['annual_dec'])) for r in rows if r.get('diff',{}).get('annual_dec') is not None]
print('n annual', len(ann), 'max=%.8f'%max(ann), 'n>0.005', sum(1 for a in ann if a>0.005), 'n>0.0005', sum(1 for a in ann if a>0.0005))
tr=[abs(float(r['diff']['total_return_pct'])) for r in rows if r.get('diff',{}).get('total_return_pct') is not None]
print('n tr', len(tr), 'max=%.6f'%max(tr), 'n>0.5', sum(1 for a in tr if a>0.5), 'n>0.05', sum(1 for a in tr if a>0.05))
rc=[r for r in rows if (r.get('ref') or {}).get('calmar') is not None]
pc=[r for r in rows if (r.get('prod') or {}).get('calmar') is not None]
print('calmar ref n', len(rc), 'prod n', len(pc))
print('calmar ref zeros', sum(1 for r in rc if not r['ref']['calmar']))
mdd0=[r['fcode'] for r in rows if (r.get('ref') or {}).get('mdd_dec') in (0,0.0)]
print('ref mdd==0', len(mdd0), mdd0[:8])
print('472007 in sample', any(r['fcode']=='472007' for r in rows))
print('summary', json.dumps(d.get('summary'), ensure_ascii=False)[:600])
