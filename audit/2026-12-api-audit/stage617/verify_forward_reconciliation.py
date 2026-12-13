# -*- coding: utf-8 -*-
"""Generate a container-side verifier for every SQL quoted in forward_reconciliation.json."""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
doc = json.load(open(os.path.join(HERE, "forward_reconciliation.json"), encoding="utf-8"))

checks = [
 ("201192", doc["reproduced_numbers"]["201192"]["sql"], doc["reproduced_numbers"]["201192"]["reproduced"]),
 ("224620", doc["reproduced_numbers"]["224620"]["sql"], doc["reproduced_numbers"]["224620"]["reproduced"]),
 ("current_obs", "SELECT COUNT(*) FROM forward_observation", doc["reproduced_numbers"]["current"]["observation_rows"]),
 ("current_join", "SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode", doc["reproduced_numbers"]["current"]["join_rows"]),
 ("current_join_nonrev", "SELECT COUNT(*) FROM forward_observation o JOIN forward_cohort c ON c.cohort_id=o.cohort_id JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE c.is_revision=0", doc["reproduced_numbers"]["current"]["join_rows_nonrevision"]),
 ("matured_join", "SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE o.status='matured'", doc["reproduced_numbers"]["current"]["matured_join"]),
 ("A", doc["maturity_definitions"]["A"]["sql"], doc["maturity_definitions"]["A"]["value"]),
 ("A2", doc["maturity_definitions"]["A_literal_no_status"]["sql"], doc["maturity_definitions"]["A_literal_no_status"]["value"]),
 ("B", doc["maturity_definitions"]["B"]["sql"], doc["maturity_definitions"]["B"]["value"]),
 ("A_formal", doc["maturity_definitions"]["A_formal"]["sql"], doc["maturity_definitions"]["A_formal"]["value"]),
 ("matured_stock", "SELECT COUNT(*) FROM forward_observation WHERE status='matured'", doc["reproduced_numbers"]["current"]["matured_stock"]),
 ("business_date_range", "SELECT MIN(business_date)||'..'||MAX(business_date) FROM forward_cohort", "2026-10-30..2026-12-11"),
 ("A_minus_A2_gap", doc["maturity_definitions"]["A_literal_no_status"]["sql"].replace("SELECT COUNT(*)", "SELECT COUNT(*) - 24979"), doc["maturity_definitions"]["A_literal_no_status"]["gap_vs_A"]),
 ("delta_23428", doc["reproduced_numbers"]["224620"]["sql"].replace("SELECT COUNT(*)", "SELECT COUNT(*) - (SELECT COUNT(*) FROM forward_observation o2 JOIN forward_cohort c2 ON c2.cohort_id=o2.cohort_id WHERE c2.created_at < '2026-12-12')"), 23428),
]

probe = '''# -*- coding: utf-8 -*-
import sqlite3, sys, json
CHECKS = json.loads(%r)
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
bad = 0
for label, sql, expect in CHECKS:
    try:
        got = c.execute(sql).fetchone()[0]
    except Exception as e:
        print("ERR ", label, e); bad += 1; continue
    ok = str(got) == str(expect)
    bad += 0 if ok else 1
    print(("OK   " if ok else "MISMATCH ") + label + " got=" + str(got) + " expect=" + str(expect))
print("FAILED", bad, "of", len(CHECKS))
sys.exit(1 if bad else 0)
''' % (json.dumps(checks, ensure_ascii=False),)

path = os.path.join(HERE, "verify_forward_probe.py")
open(path, "w", encoding="utf-8").write(probe)
print("wrote", path, len(checks), "checks")
