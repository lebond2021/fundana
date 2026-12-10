
import sqlite3
c = sqlite3.connect("/app/var/db/fundana.db")
def q(s,p=()): return [tuple(r) for r in c.execute(s,p)]
print("total rows:", q("SELECT COUNT(*) FROM nav_cross_check")[0])
print("by field:", q("SELECT field, COUNT(*) FROM nav_cross_check GROUP BY 1"))
print("unit_nav rows:", q("SELECT COUNT(*) FROM nav_cross_check WHERE field='unit_nav'")[0])
print("null delta_abs:", q("SELECT COUNT(*) FROM nav_cross_check WHERE field='unit_nav' AND delta_abs IS NULL")[0])
print("null delta_rel:", q("SELECT COUNT(*) FROM nav_cross_check WHERE field='unit_nav' AND delta_rel IS NULL")[0])
base = "FROM nav_cross_check WHERE field='unit_nav' AND delta_abs IS NOT NULL"
old = q(f"SELECT COUNT(*) {base} AND (delta_abs<=0.001 OR (delta_rel IS NOT NULL AND delta_rel<=0.01))")[0][0]
newp = q(f"SELECT COUNT(*) {base} AND (delta_abs<=0.0005 OR (delta_rel IS NOT NULL AND delta_rel<=0.001 AND delta_abs<=0.002))")[0][0]
print("old pass:", old, "new pass:", newp)
print("new-not-old (should be 0):", q(f"SELECT COUNT(*) {base} AND (delta_abs<=0.0005 OR (delta_rel IS NOT NULL AND delta_rel<=0.001 AND delta_abs<=0.002)) AND NOT (delta_abs<=0.001 OR (delta_rel IS NOT NULL AND delta_rel<=0.01))")[0][0])
print("old-not-new:", q(f"SELECT COUNT(*) {base} AND (delta_abs<=0.001 OR (delta_rel IS NOT NULL AND delta_rel<=0.01)) AND NOT (delta_abs<=0.0005 OR (delta_rel IS NOT NULL AND delta_rel<=0.001 AND delta_abs<=0.002))")[0][0])
print("pure abs 0.001:", q(f"SELECT COUNT(*) {base} AND delta_abs<=0.001")[0][0])
print("by source pair:", q("SELECT source_a, source_b, COUNT(*) FROM nav_cross_check WHERE field='unit_nav' GROUP BY 1,2"))
print("old pass by pair:", q("SELECT source_a,source_b,COUNT(*) FROM nav_cross_check WHERE field='unit_nav' AND delta_abs IS NOT NULL AND (delta_abs<=0.001 OR (delta_rel IS NOT NULL AND delta_rel<=0.01)) GROUP BY 1,2"))
print("status dist:", q("SELECT status, COUNT(*) FROM nav_cross_check WHERE field='unit_nav' GROUP BY 1"))
