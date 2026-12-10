import json, collections, os
base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
types = json.load(open(os.path.join(base, "drafts", "codes_by_type.json"), encoding="utf-8"))
print("types in mapping:", {k: len(v) for k, v in types.items()})
rows = [json.loads(l) for l in open(os.path.join(base, "samples_em03.jsonl"), encoding="utf-8") if l.strip()]
seen = {r["fcode"] for r in rows}
for t, codes in types.items():
    s = set(codes)
    print("  %-14s total=%3d seen=%3d gsz=%3d" % (t, len(s), len(s & seen),
          len({r["fcode"] for r in rows if r["fcode"] in s and r.get("gsz") is not None})))
print("\n== pcap r2 em03 requests ==")
p = os.path.join(base, "pcap_r2.jsonl")
for line in open(p, encoding="utf-8"):
    d = json.loads(line)
    if "em03" in str(d.get("eid","")).lower() or "Valuation" in str(d.get("url","")):
        print("  %s codes_in_url=%s bytes=%s status=%s n_ret=%s" % (d.get("ts"), d.get("n_codes"), d.get("bytes"), d.get("status"), d.get("n_rows")))
