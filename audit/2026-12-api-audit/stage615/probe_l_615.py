import sqlite3, json
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
def q(s,p=()):
    return [dict(r) for r in c.execute(s,p)]
out = {}
out['estab_source_hist'] = q("SELECT json_extract(evidence,'$.estab_source') s, COUNT(*) n FROM fund_lifecycle_state WHERE estab_date IS NOT NULL GROUP BY 1 ORDER BY 2 DESC")
out['due_from_hist'] = q("SELECT json_extract(evidence,'$.due_from') d, COUNT(*) n FROM fund_lifecycle_state GROUP BY 1 ORDER BY 2 DESC LIMIT 20")
out['due_from_window'] = q("SELECT json_extract(evidence,'$.due_from') d, COUNT(*) n FROM fund_lifecycle_state WHERE json_extract(evidence,'$.due_from') BETWEEN '2026-12-01' AND '2027-02-01' GROUP BY 1 ORDER BY 1")
out['future'] = q("SELECT l.fcode, l.estab_date, f.first_seen_date, l.lifecycle_state, l.availability_state, json_extract(l.evidence,'$.estab_source') src, json_extract(l.evidence,'$.due_from') due_from FROM fund_lifecycle_state l LEFT JOIN fund f ON f.fcode=l.fcode WHERE l.estab_date > '2026-12-12' ORDER BY l.estab_date, l.fcode")
out['sample'] = q("SELECT l.fcode, l.estab_date, f.first_seen_date, l.lifecycle_state, l.availability_state, json_extract(l.evidence,'$.estab_source') src, json_extract(l.evidence,'$.due_from') due_from FROM fund_lifecycle_state l LEFT JOIN fund f ON f.fcode=l.fcode WHERE l.fcode IN ('031128','031819','032220','960034','032325') ORDER BY l.fcode")
print(json.dumps(out, ensure_ascii=False, default=str))