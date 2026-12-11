import sqlite3, sys
sys.path.insert(0, "/opt/src")
from fundana.metrics import totalreturn as tr
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
rows = tr.load_rows(c, "008012", "2025-12-10", "2026-12-10")
print("n", len(rows))
for i in range(1, min(9, len(rows))):
    a, b = rows[i-1], rows[i]
    ratio = b.unit_nav / a.unit_nav - 1
    g = (b.growth_pct or 0.0) / 100.0
    print(a.nav_date, "->", b.nav_date, "nav", a.unit_nav, b.unit_nav,
          "ratio %.6f" % ratio, "growth %.6f" % g, "diff_pp %.4f" % ((g - ratio)*100))
