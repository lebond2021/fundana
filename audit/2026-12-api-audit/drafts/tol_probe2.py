
import sqlite3, json
c = sqlite3.connect("/app/var/db/fundana.db")
c.row_factory = sqlite3.Row
def q(s,p=()): return [dict(r) for r in c.execute(s,p)]
def one(s,p=()): return q(s,p)[0]
print("A total:", one("SELECT COUNT(*) n FROM nav_cross_check WHERE field='unit_nav'"))
print("A null delta:", one("SELECT COUNT(*) n FROM nav_cross_check WHERE field='unit_nav' AND delta_abs IS NULL"))
print("status x pair:", q("SELECT source_a,source_b,status,COUNT(*) n FROM nav_cross_check WHERE field='unit_nav' GROUP BY 1,2,3 ORDER BY 1,2,3"))
same = "field='unit_nav' AND delta_abs IS NOT NULL AND status IN ('pass','mismatch')"
print("B same-date:", one(f"SELECT COUNT(*) n FROM nav_cross_check WHERE {same}"))
print("C misaligned:", one("SELECT COUNT(*) n FROM nav_cross_check WHERE field='unit_nav' AND status NOT IN ('pass','mismatch')"))
for name, cond in [("old","(delta_abs<=0.001 OR (delta_rel IS NOT NULL AND delta_rel<=0.01))"),
                   ("new","(delta_abs<=0.0005 OR (delta_rel IS NOT NULL AND delta_rel<=0.001 AND delta_abs<=0.002))"),
                   ("abs_only","delta_abs<=0.001")]:
    a = one(f"SELECT COUNT(*) n FROM nav_cross_check WHERE field='unit_nav' AND delta_abs IS NOT NULL AND {cond}")["n"]
    b = one(f"SELECT COUNT(*) n FROM nav_cross_check WHERE {same} AND {cond}")["n"]
    print(name, "on all:", a, "on same-date:", b)
print("new-not-old same-date:", one(f"SELECT COUNT(*) n FROM nav_cross_check WHERE {same} AND (delta_abs<=0.0005 OR (delta_rel IS NOT NULL AND delta_rel<=0.001 AND delta_abs<=0.002)) AND NOT (delta_abs<=0.001 OR (delta_rel IS NOT NULL AND delta_rel<=0.01))")["n"])
print("old-not-new same-date:", one(f"SELECT COUNT(*) n FROM nav_cross_check WHERE {same} AND (delta_abs<=0.001 OR (delta_rel IS NOT NULL AND delta_rel<=0.01)) AND NOT (delta_abs<=0.0005 OR (delta_rel IS NOT NULL AND delta_rel<=0.001 AND delta_abs<=0.002))")["n"])
print("same-date by pair:", q(f"SELECT source_a,source_b,COUNT(*) n, SUM(status='mismatch') mm FROM nav_cross_check WHERE {same} GROUP BY 1,2"))
print("misaligned by pair:", q("SELECT source_a,source_b,status,COUNT(*) n FROM nav_cross_check WHERE field='unit_nav' AND status NOT IN ('pass','mismatch') GROUP BY 1,2,3"))
print("rel-only pass (old):", one(f"SELECT COUNT(*) n FROM nav_cross_check WHERE {same} AND NOT (delta_abs<=0.001) AND delta_rel<=0.01")["n"])
print("rel-only pass by pair:", q(f"SELECT source_a,source_b,COUNT(*) n FROM nav_cross_check WHERE {same} AND NOT (delta_abs<=0.001) AND delta_rel<=0.01 GROUP BY 1,2"))
