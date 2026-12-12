
import urllib.request, json, re, sys
def get(url, ref='https://fundf10.eastmoney.com/'):
    req=urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36','Referer':ref,'Accept':'*/*'})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.status, r.read().decode('utf-8','replace')
tests=[
 ('api-lsjz','https://api.fund.eastmoney.com/f10/lsjz?fundCode=000415&pageIndex=1&pageSize=6'),
 ('f10-per20','https://fundf10.eastmoney.com/F10DataApi.aspx?type=lsjz&code=000415&page=1&per=20&sdate=&edate='),
 ('pzd','https://fund.eastmoney.com/pingzhongdata/000415.js?v=20261211'),
]
for name,u in tests:
    try:
        st,b=get(u)
        print(name, st, len(b), repr(b[:220]))
        if name=='pzd':
            m=re.findall(r'data:\[\[(\d{13}),([0-9.]+)', b)
            print('  last pts', m[-3:] if m else None)
        else:
            print('  dates', re.findall(r'\d{4}-\d{2}-\d{2}', b)[:6])
    except Exception as e:
        print(name,'ERR',type(e).__name__,str(e)[:120])
