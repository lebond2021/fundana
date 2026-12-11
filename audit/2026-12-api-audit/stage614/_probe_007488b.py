import sqlite3, sys
sys.path.insert(0, "/opt/src")
from fundana.metrics import totalreturn as tr
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
s = tr.build_returns(c, "007488", as_of="2026-12-10", mode="event")
print("days", s.days, "span", s.span_days, "basis", s.basis_counts(), "dropped", s.dropped)
for i, r in enumerate(s.returns):
    if r is not None and r <= -0.5:
        print("BADLEG", i, s.basis[i], r)
rows = tr.load_rows(c, "007488", "2025-12-10", "2026-12-10")
print("nrows", len(rows))
for i in range(1, len(rows)):
    a, b = rows[i-1], rows[i]
    if b.acc_nav is not None and a.acc_nav is not None and a.unit_nav:
        d = (b.acc_nav - a.acc_nav)/a.unit_nav
        if d <= -0.5:
            print("ACC", a.nav_date, a.acc_nav, "->", b.nav_date, b.acc_nav, "nav", a.unit_nav, b.unit_nav, "d", d)
