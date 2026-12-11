import json,os,glob
d=r"C:/Users/nick/Documents/fund/fund/audit/2026-12-api-audit/stage612/"
for n in ["publication_eligibility","lifecycle_intersect","holdings_reconcile","fees_boards_diff","forward_diff","recovery_capability"]:
    p=os.path.join(d,n+".json"); m=os.path.join(d,n+".md")
    ok="MISSING"; top=""
    try:
        j=json.load(open(p,encoding="utf-8")); ok="ok"; top=",".join(list(j.keys())[:6])
    except Exception as e: ok="ERR:"+str(e)[:80]
    print(f"{n:26s} json={os.path.getsize(p) if os.path.exists(p) else 0:8d}B {ok:6s} md={os.path.getsize(m) if os.path.exists(m) else 0:6d}B top={top}")
