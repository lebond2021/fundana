import json, collections, os
base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
types = json.load(open(os.path.join(base, "drafts", "codes_by_type.json"), encoding="utf-8"))
code2type = {}
for t, codes in types.items():
    for c in codes: code2type[c] = t
all_codes = set(code2type)
rows = [json.loads(l) for l in open(os.path.join(base, "samples_em03.jsonl"), encoding="utf-8") if l.strip()]
got = {r["fcode"] for r in rows}
print("samples:", len(rows), "codes seen:", len(got), "expected:", len(all_codes))
print("missing codes:", sorted(all_codes - got)[:30], "..." if len(all_codes-got)>30 else "")
ts = sorted({r["ts"] for r in rows})
print("ts range:", ts[0], "->", ts[-1], "distinct:", len(ts))
latest = ts[-1]
by_type = collections.defaultdict(lambda: [0,0,0])
for r in rows:
    if r["ts"] != latest: continue
    t = code2type.get(r["fcode"], "?")
    by_type[t][0] += 1
    if r.get("gsz") is not None: by_type[t][1] += 1
    gz = r.get("gztime") or ""
    if gz.startswith("2026-12-08"): by_type[t][2] += 1
print("\n== coverage by type (round %s) ==" % latest)
for t,(n,g,t2) in sorted(by_type.items(), key=lambda x:-x[1][0]):
    print("  %-14s n=%3d gsz=%3d (%5.1f%%) today=%3d" % (t, n, g, 100.0*g/n if n else 0, t2))
seq = collections.defaultdict(list)
for r in rows:
    if r.get("gsz") is not None:
        seq[r["fcode"]].append((r["ts"][11:19], r["gsz"], r.get("gszzl"), r.get("gztime"), r.get("nav"), r.get("pdate")))
print("\n== funds with any gsz: %d ==" % len(seq))
for c, s in list(seq.items())[:15]:
    print("  %s %s n=%d" % (c, code2type.get(c,"?"), len(s)))
    for x in s[:3]: print("     ", x)
