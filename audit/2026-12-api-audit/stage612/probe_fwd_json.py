
import json,os
p='C:/Users/nick/Documents/fund/fund/audit/2026-12-api-audit/stage611/forward611.json'
print(os.path.getsize(p))
d=json.load(open(p,encoding='utf-8'))
print(type(d), list(d.keys())[:20] if isinstance(d,dict) else len(d))
if isinstance(d,dict):
    for k,v in d.items():
        print(k, type(v).__name__, (len(v) if hasattr(v,'__len__') else v))
