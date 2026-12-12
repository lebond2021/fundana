import json, sys
d = json.load(sys.stdin)
blk = ((d.get("data") or {}).get("checks") or {})
print("checks keys", list(blk))
nav = blk.get("nav") or {}
cov = nav.get("coverage") or {}
print("nav.status", nav.get("status"), "| detail", str(nav.get("detail"))[:220])
print("published", json.dumps(cov.get("published"), ensure_ascii=False))
print("current", json.dumps(cov.get("current_candidate"), ensure_ascii=False))
print("delta_pp", cov.get("delta_pp"))
print("drift", json.dumps(cov.get("drift"), ensure_ascii=False)[:800])
print("conflicts", json.dumps(nav.get("conflicts"), ensure_ascii=False)[:500])
print("stall", json.dumps(blk.get("stall"), ensure_ascii=False)[:400])
