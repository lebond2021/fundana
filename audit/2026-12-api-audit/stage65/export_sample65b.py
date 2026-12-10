import json, random, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
DATES = ["2026-12-08", "2026-12-09"]
rnd = random.Random(20261210)
screen = [r["fcode"] for r in conn.execute("SELECT fcode FROM fund_nav_daily WHERE nav_date=? ORDER BY fcode", (DATES[0],))]
rnd.shuffle(screen); screen = screen[:35]
gaps = [r["fcode"] for r in conn.execute("SELECT DISTINCT fcode FROM nav_gap_queue WHERE reason IN ('missing_on_as_of','historical_gap') ORDER BY fcode")]
rnd.shuffle(gaps); gaps = gaps[:15]
never = [r["fcode"] for r in conn.execute("SELECT DISTINCT fcode FROM nav_gap_queue WHERE reason='never_nav' ORDER BY fcode")]
rnd.shuffle(never); never = never[:10]
seen, allc = set(), []
for c in screen + gaps + never:
    if c not in seen:
        seen.add(c); allc.append(c)
canon = {}
for d in DATES:
    m = {}
    q = "SELECT fcode, nav_date, unit_nav FROM fund_nav_daily WHERE fcode IN (%s) AND nav_date=?" % ",".join("?"*len(allc))
    for r in conn.execute(q, allc + [d]):
        m[r["fcode"]] = {"nav_date": r["nav_date"], "unit_nav": r["unit_nav"]}
    canon[d] = m
print(json.dumps({"dates": DATES, "sample": {"screening": screen, "gap": gaps, "never": never, "all": allc},
                  "canonical_by_date": canon}, ensure_ascii=False))
