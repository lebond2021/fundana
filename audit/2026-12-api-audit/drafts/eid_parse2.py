import json, glob, os, collections, sqlite3
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
def load(path):
    raw = open(path, "rb").read()
    for enc in ("utf-8", "gb18030"):
        try:
            return json.loads(raw.decode(enc)), enc
        except Exception:
            continue
    return None, None
print("== round-2 EID: per-file summary ==")
for p in sorted(glob.glob(os.path.join(root, "evidence2", "EID-01", "r2_*.body"))):
    doc, enc = load(p)
    if not isinstance(doc, dict):
        print(os.path.basename(p), "not json"); continue
    rows = [r for r in (doc.get("aaData") or []) if isinstance(r, dict)]
    dates = [r.get("valuationDate") for r in rows]
    vals = [(r.get("valuationDate"), r.get("shareNetValue"), r.get("totalNetValue"), r.get("gainPer")) for r in rows if r.get("shareNetValue") or r.get("gainPer")]
    print("%-34s rows=%2d total=%s uniq_dates=%d latest=%s with_values=%d" % (
        os.path.basename(p), len(rows), doc.get("iTotalRecords"), len(set(dates)),
        max(dates) if dates else "-", len(vals)))
    if vals[:2]: print("     ", vals[:2])
print("\n== cross-check EID vs DB for latest date ==")
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True) if False else None
