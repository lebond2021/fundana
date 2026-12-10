import json, glob, os, collections
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
def load(path):
    raw = open(path, "rb").read()
    for enc in ("utf-8", "gb18030"):
        try:
            return json.loads(raw.decode(enc)), enc
        except Exception:
            continue
    return None, None
print("== round-1 EID bodies ==")
for p in sorted(glob.glob(os.path.join(root, "evidence", "EID-01", "*.body"))):
    doc, enc = load(p)
    if not isinstance(doc, dict):
        print(os.path.basename(p), "not json"); continue
    rows = doc.get("aaData") or []
    dates = [r.get("valuationDate") for r in rows if isinstance(r, dict)]
    print("%-42s enc=%s total=%s rows=%d dates=%s" % (os.path.basename(p), enc, doc.get("iTotalRecords"), len(rows), dates[:6]))
    if rows and isinstance(rows[0], dict):
        r = rows[0]
        print("   shareNetValue=%r totalNetValue=%r gainPer=%r code=%r name=%r" % (
            r.get("shareNetValue"), r.get("totalNetValue"), r.get("gainPer"), r.get("code"), r.get("shortName")))
print("\n== round-2 wide 000003: duplicate analysis ==")
p = sorted(glob.glob(os.path.join(root, "evidence2", "EID-01", "r2_wide_000003_*.body")))[0]
doc, enc = load(p)
rows = doc["aaData"]
by = collections.defaultdict(list)
for r in rows:
    by[r.get("valuationDate")].append(r)
for d, rs in sorted(by.items(), reverse=True)[:4]:
    print("  %s n=%d ids=%s values=%s" % (d, len(rs), [r.get("idStr") for r in rs],
          [(r.get("shareNetValue"), r.get("totalNetValue"), r.get("gainPerBai")) for r in rs]))
