
import sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
targets = {
 "run_stage": ["detail_json"],
 "screen_run": ["freshness_json","board_trim_json"],
 "run_context_v2": ["pools_json"],
 "publication_gate": ["blocks_json","warnings_json","checks_json"],
 "publication": ["*"],
 "screen_run_input": ["metric_json","pcts_json","scores_json","coverage_json","reason_codes_json","metric_flags_json"],
 "run": ["*"],
 "screen_batch": ["freeze_detail_json"],
 "screening_snapshot": ["*"],
 "shadow_cohort": ["freeze_json"],
 "forward_cohort": ["freeze_json"],
}
for t, cols in targets.items():
    if cols == ["*"]:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(%s)" % t)]
    for c in cols:
        try:
            n = conn.execute("SELECT COUNT(*) FROM %s WHERE CAST(%s AS TEXT) LIKE '%%55.3053%%'" % (t, c)).fetchone()[0]
        except Exception as e:
            continue
        if n:
            print("HIT", t, c, n)
            rows = conn.execute("SELECT rowid, * FROM %s WHERE CAST(%s AS TEXT) LIKE '%%55.3053%%' LIMIT 2" % (t,c)).fetchall()
            for r in rows[:1]:
                s = str(r)
                i = s.find("55.3053")
                print("   ...", s[max(0,i-600):i+300].replace("\n"," "))
