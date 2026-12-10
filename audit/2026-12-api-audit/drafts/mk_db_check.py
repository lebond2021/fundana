import json, os
base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
types = json.load(open(os.path.join(base, "drafts", "codes_by_type.json"), encoding="utf-8"))
rows = [json.loads(l) for l in open(os.path.join(base, "samples_em03.jsonl"), encoding="utf-8") if l.strip()]
seen = {r["fcode"] for r in rows}
idx = [c for t, v in types.items() if t.startswith("\u6307\u6570") for c in v]
idx_missing = [c for c in idx if c not in seen]
null_codes = sorted({r["fcode"] for r in rows if r.get("gsz") is None})
lines = []
lines.append("import sqlite3")
lines.append("con = sqlite3.connect('/app/var/db/fundana.db')")
lines.append("idx_missing = " + repr(idx_missing))
lines.append("null_codes = " + repr(null_codes))
lines.append("q = 'select fcode,name,type_text,fund_status from fund where fcode in (' + ','.join('?'*len(idx_missing)) + ')'")
lines.append("print('== index-type codes with 0 rows (%d) ==' % len(idx_missing))")
lines.append("for r in con.execute(q, idx_missing): print('  ', r)")
lines.append("q2 = 'select type_text, count(*) from fund where fcode in (' + ','.join('?'*len(null_codes)) + ') group by type_text'")
lines.append("print('== null-gsz codes composition (%d) ==' % len(null_codes))")
lines.append("for r in con.execute(q2, null_codes): print('  ', r)")
open(os.path.join(base, "drafts", "db_check_gen.py"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
print("generated idx_missing=%d null=%d" % (len(idx_missing), len(null_codes)))
