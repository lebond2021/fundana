import json
import sqlite3

c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
run = c.execute("SELECT run_id FROM screen_run ORDER BY business_date DESC LIMIT 1").fetchone()["run_id"]
rows = [dict(r) for r in c.execute(
    "SELECT board, fcode, rank, formal_score, rank_score FROM screen_pick WHERE run_id=?", (run,))]
boards = sorted({r["board"] for r in rows})
members = {b: {r["fcode"] for r in rows if r["board"] == b} for b in boards}
ov = {}
for i, a in enumerate(boards):
    for b in boards[i + 1:]:
        inter = members[a] & members[b]
        union = members[a] | members[b]
        if inter:
            ov["%s|%s" % (a, b)] = {"inter": len(inter),
                                    "jaccard": round(len(inter) / len(union), 3)}
cols = [r[1] for r in c.execute("PRAGMA table_info(screen_pick)")]
print(json.dumps({"run_id": run, "boards": {b: len(members[b]) for b in boards},
                  "overlaps": ov, "screen_pick_cols": cols}, ensure_ascii=False, indent=1))
