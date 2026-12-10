import json, collections, os
base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
rows = [json.loads(l) for l in open(os.path.join(base, "samples_em03.jsonl"), encoding="utf-8") if l.strip()]
seq = collections.defaultdict(list)
for r in rows:
    seq[r["fcode"]].append(r)
print("funds with gsz:", sum(1 for v in seq.values() if any(x.get("gsz") is not None for x in v)))
diffs = []
changed = 0
static_but_time_adv = 0
for c, v in seq.items():
    g = [x for x in v if x.get("gsz") is not None]
    if not g: continue
    for x in g:
        diffs.append((x["gsz"] - x["nav"], x.get("gszzl")))
    vals = {x["gsz"] for x in g}
    times = {x.get("gztime") for x in g}
    if len(vals) == 1 and len(times) > 1: static_but_time_adv += 1
    if len(vals) > 1: changed += 1
print("gsz-nav samples:", len(diffs))
import statistics as st
ds = sorted(abs(d[0]) for d in diffs)
print("abs(gsz-nav): p50 %.6f p90 %.6f max %.6f" % (st.median(ds), ds[int(len(ds)*0.9)], ds[-1]))
zs = sorted(abs(d[1] or 0) for d in diffs)
print("abs(gszzl)%%: p50 %.4f p90 %.4f max %.4f" % (st.median(zs), zs[int(len(zs)*0.9)], zs[-1]))
print("funds where gsz never changed but gztime advanced:", static_but_time_adv)
print("funds where gsz changed at least once:", changed)
print("\nnonzero gszzl samples:", sum(1 for d in diffs if (d[1] or 0) != 0), "/", len(diffs))
for c, v in list(seq.items())[:40]:
    g = [x for x in v if x.get("gsz") is not None]
    if not g: continue
    print("  %s nav=%s gsz=%s gszzl=%s times=%s" % (c, g[0]["nav"], [x["gsz"] for x in g], [x.get("gszzl") for x in g], [x.get("gztime") for x in g]))
