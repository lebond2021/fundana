import json, random, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
AS_OF = "2026-12-08"
rnd = random.Random(20261210)
screen = [r["fcode"] for r in conn.execute("SELECT fcode FROM fund_nav_daily WHERE nav_date=? ORDER BY fcode", (AS_OF,))]
rnd.shuffle(screen); screen = screen[:35]
gaps = [r["fcode"] for r in conn.execute("SELECT DISTINCT fcode FROM nav_gap_queue WHERE reason IN ('missing_on_as_of','historical_gap') ORDER BY fcode")]
rnd.shuffle(gaps); gaps = gaps[:15]
never = [r["fcode"] for r in conn.execute("SELECT DISTINCT fcode FROM nav_gap_queue WHERE reason='never_nav' ORDER BY fcode")]
rnd.shuffle(never); never = never[:10]
seen, allc = set(), []
for c in screen + gaps + never:
    if c not in seen:
        seen.add(c); allc.append(c)
latest = {}
q = "SELECT fcode, nav_date, unit_nav FROM fund_nav_daily WHERE fcode IN (%s) AND nav_date<=? ORDER BY fcode, nav_date DESC" % ",".join("?"*len(allc))
for r in conn.execute(q, allc + [AS_OF]):
    latest.setdefault(r["fcode"], {"nav_date": r["nav_date"], "unit_nav": r["unit_nav"]})
print(json.dumps({"as_of": AS_OF, "sample": {"screening": screen, "gap": gaps, "never": never, "all": allc}, "canonical": latest}, ensure_ascii=False))
