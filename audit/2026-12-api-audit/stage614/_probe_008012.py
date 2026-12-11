import sqlite3, sys
sys.path.insert(0, "/opt/src")
from fundana.metrics import totalreturn as tr
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
ev = tr.load_events(c, "008012", "2025-12-10", "2026-12-10")
print("events", ev)
rows = tr.load_rows(c, "008012", "2025-12-10", "2026-12-10")
print("rows", len(rows), rows[0].nav_date, rows[-1].nav_date)
s = tr.build_returns(c, "008012", as_of="2026-12-10", mode="event")
print("basis", s.basis_counts(), "seen", s.events_seen, "applied", s.events_applied, "orphan", s.events_orphan)
import math
prod = 1.0
for r in s.returns:
    prod *= (1 + r)
print("total", (prod - 1) * 100)
for i, d in enumerate(s.days):
    if s.basis[i] == "event":
        print("EVLEG", d, s.returns[i], "prev", s.days[i-1] if i else None)
# nav ratio total
nav0 = rows[0].unit_nav; nav1 = rows[-1].unit_nav
print("nav_ratio_total", (nav1/nav0-1)*100)
