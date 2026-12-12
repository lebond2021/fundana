
import urllib.request, json, sys
def get(code):
    url='https://fundf10.eastmoney.com/F10DataApi.aspx?type=lsjz&code=%s&page=1&per=6'%code
    req=urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64)','Referer':'https://fundf10.eastmoney.com/'})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.status, r.read().decode('utf-8','replace')
for c in ('000415','006150'):
    try:
        st,body=get(c)
        print(c, st, len(body), body[:400].replace('\n',' '))
    except Exception as e:
        print(c,'ERR',type(e).__name__,e)
