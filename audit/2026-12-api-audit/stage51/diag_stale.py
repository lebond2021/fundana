import sqlite3, sys, json
sys.path.insert(0, "/app")
conn = sqlite3.connect("/app/var/db/fundana.db")
conn.row_factory = sqlite3.Row
from fundana.config import load_config
from fundana.validate import cross
cfg = load_config("/app")
BD = "2026-12-08"
clause, tp = cross.fundtypes.where(cfg=cfg, column="f.type_group")
rows = conn.execute("SELECT s.code, s.unit_nav AS a_nav, s.nav_date_md, s.raw_sha256"
                    " FROM src_snapshot_status s JOIN fund f ON f.fcode=s.code AND " + clause +
                    " WHERE s.business_date=?", (*tp, BD)).fetchall()
allrows = conn.execute("SELECT code, nav_date_md, raw_sha256 FROM src_snapshot_status WHERE business_date=?", (BD,)).fetchall()
r1, s1 = cross._raw_snapshot_dates(conn, rows)
r2, s2 = cross._raw_snapshot_dates(conn, allrows)
print("bond_rows", len(rows), "raw_codes", len(r1), "stale", s1)
print("all_rows", len(allrows), "raw_codes", len(r2), "stale", s2)
diff = [(r["code"], (r["nav_date_md"] or "").strip(), r1.get(r["code"])) for r in rows
        if r1.get(r["code"]) and (r["nav_date_md"] or "").strip() != r1[r["code"]]]
print("bond_diff", len(diff), diff[:8])
import collections
print("stored_hist_bond", collections.Counter([(r["nav_date_md"] or "").strip() for r in rows]).most_common(6))
print("raw_hist_bond", collections.Counter([r1[r["code"]] for r in rows if r["code"] in r1]).most_common(6))
