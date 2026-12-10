import json, glob, os
base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "evidence2", "EID-01")
path = sorted(glob.glob(os.path.join(base, "r2_wide_000003_*.body")))[0]
doc = json.load(open(path, encoding="utf-8"))
rows = doc["aaData"]
print("dates:", [r.get("valuationDate") for r in rows])
r = rows[0]
print("\nfull first row:")
print(json.dumps(r, ensure_ascii=False, indent=1)[:2500])
