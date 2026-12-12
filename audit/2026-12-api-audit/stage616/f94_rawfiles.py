import json, os, hashlib, gzip
base = r"C:\Users\nick\Documents\fund\fund\var\raw\sha256"
d = json.load(open(r"C:\Users\nick\Documents\fund\fund\audit\2026-12-api-audit\stage616\f94_final_inputs.json", encoding="utf-8"))
out = {}
for o in d["raw_object"]:
    s = o["sha256"]
    p = os.path.join(base, s[:2], s + ".gz")
    ok = os.path.exists(p)
    rec = {"sha256": s, "host_path": p.replace("\\", "/"), "exists": ok}
    if ok:
        rec["file_bytes"] = os.path.getsize(p)
        try:
            data = gzip.open(p, "rb").read()
            rec["uncompressed_bytes"] = len(data)
            rec["sha256_of_uncompressed"] = hashlib.sha256(data).hexdigest()
            rec["sha_matches_uncompressed"] = rec["sha256_of_uncompressed"] == s
        except Exception as e:
            rec["err"] = str(e)
    out[s] = rec
print(json.dumps(out, ensure_ascii=False, indent=1))