
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(sql, args=()):
    return conn.execute(sql, args).fetchall()
run = "20261209T073753-screen-a6bbca"

print("== screen_threshold columns ==")
print([r[1] for r in q("PRAGMA table_info(screen_threshold)")])

print("== picks by board ==")
boards = {}
for r in q("SELECT board, fcode, rank FROM screen_pick WHERE run_id=? ORDER BY board, rank", (run,)):
    boards.setdefault(r["board"], []).append(r["fcode"])
for b, v in boards.items(): print(b, len(v), v[:5])

names = ["bond_stable","bond_enhanced","bond_core","bond_core10","bond_long","bond_watch","bond_locked","bond_rookie"]
sets = {b: set(boards.get(b, [])) for b in names}
print("== overlap counts ==")
hdr = "        " + " ".join("%6s" % n.replace("bond_","")[:6] for n in names); print(hdr)
for a in names:
    row = "%-8s" % a.replace("bond_","")
    for b in names:
        row += " %6d" % len(sets[a] & sets[b])
    print(row)
print("== jaccard ==")
for a in names:
    line = []
    for b in names:
        u = len(sets[a] | sets[b])
        line.append("%.3f" % (len(sets[a] & sets[b])/u if u else 0.0))
    print("%-9s" % a.replace("bond_",""), " ".join(line))

print("== containment checks ==")
print("core10<=core", sets["bond_core10"] <= sets["bond_core"], "core<=stable", sets["bond_core"] <= sets["bond_stable"])
print("core10- core:", sorted(sets["bond_core10"] - sets["bond_core"]))
print("core - stable:", sorted(sets["bond_core"] - sets["bond_stable"]))
print("stable - core:", len(sets["bond_stable"] - sets["bond_core"]))
