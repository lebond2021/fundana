import json
import sqlite3

c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row


def picks(run_like):
    run = c.execute("SELECT run_id, nav_as_of FROM screen_run WHERE run_id LIKE ?"
                    " ORDER BY created_at DESC LIMIT 1", (run_like,)).fetchone()
    rows = [dict(r) for r in c.execute(
        "SELECT board, fcode, rank FROM screen_pick WHERE run_id=?", (run["run_id"],))]
    return run, rows


old_run, old = picks("%073753-screen-a6bbca%")
new_run, new = picks("%171730-screen-b1afd9%")


def by_board(rows):
    out = {}
    for r in rows:
        out.setdefault(r["board"], []).append(r)
    return out


ob, nb = by_board(old), by_board(new)
out = {"old_run": dict(old_run), "new_run": dict(new_run), "boards": {}}
for b in sorted(set(ob) | set(nb)):
    o = {r["fcode"] for r in ob.get(b, [])}
    n = {r["fcode"] for r in nb.get(b, [])}
    out["boards"][b] = {"old": len(o), "new": len(n), "kept": len(o & n),
                        "entered": len(n - o), "left": len(o - n),
                        "turnover_pct": round(100.0 * len(n - o) / max(1, len(o)), 1)}
print(json.dumps(out, ensure_ascii=False, indent=1))
