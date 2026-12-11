import json, urllib.request
def get(p):
    with urllib.request.urlopen("http://127.0.0.1:8091"+p, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))
out={}
r=get("/api/v1/rankings?board=bond_stable&limit=3")
d=r["data"]; m=r["meta"]
out["rankings"]={"total":m.get("total"),"nav_as_of":m.get("nav_as_of"),
 "rows":[{"fcode":x.get("fcode"),"buyable":x.get("buyable_label"),"state":x.get("buyable_state"),"as_of":x.get("buyable_as_of")} for x in d]}
f=get("/api/v1/funds/472007")
fund=f["data"]["fund"]; buy=f["data"].get("buyable") or {}
out["fund"]={"fcode":fund.get("fcode"),"name":fund.get("name"),"buyable":buy.get("buyable_state")}
c=get("/api/v1/coverage/status")["data"]
out["coverage"]={k:c.get(k) for k in ("generation","nav_as_of","status","publication_id")}
print(json.dumps(out,ensure_ascii=False,indent=1))
