
import json, sqlite3
c = sqlite3.connect('/app/var/db/fundana.db')
codes = [r[0] for r in c.execute("""SELECT DISTINCT q.fcode FROM nav_gap_queue q
WHERE q.reason='never_nav' AND q.resolved_at IS NULL ORDER BY q.fcode""")]
missing = [r[0] for r in c.execute("""SELECT DISTINCT q.fcode FROM nav_gap_queue q
WHERE q.reason='missing_on_as_of' AND q.resolved_at IS NULL ORDER BY q.fcode""")]
import random
random.seed(20261209)
sample_missing = sorted(random.sample(missing, min(30, len(missing))))
print(json.dumps({"never_nav": codes, "missing_sample": sample_missing,
                  "missing_total": len(missing)}, ensure_ascii=False))
