
import sqlite3, json
codes = ["000108","000421","000435","000463","000466","000510","000113","000202","000225","000237","000246","000247","000269","000316","000160","000582","001859","002048","002476","002948","000140","000951","000087","003083","003085","003814","003817","003932","003934","003995","004085","005581","000400","000502","002719","003488","090008","000798","165809"]
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
q = "select fcode,name,type_text,type_group,estab_date,fund_status,identity_status,quarantine_reason,first_seen_date,last_seen_date,updated_at from fund where fcode in (%s)" % ",".join("?"*len(codes))
rows = {r["fcode"]: dict(r) for r in c.execute(q, codes)}
lc = {}
try:
    lcols = [r[1] for r in c.execute("PRAGMA table_info(fund_lifecycle)")]
    for r in c.execute("select * from fund_lifecycle where fcode in (%s)" % ",".join("?"*len(codes)), codes):
        d = dict(zip(lcols, tuple(r)))
        lc[d.get("fcode")] = d
except Exception as e:
    lc = {"_err": str(e)}
cov = {}
try:
    ccols = [r[1] for r in c.execute("PRAGMA table_info(fund_coverage)")]
    for r in c.execute("select * from fund_coverage where fcode in (%s)" % ",".join("?"*len(codes)), codes):
        d = dict(zip(ccols, tuple(r)))
        cov[d.get("fcode")] = d
except Exception as e:
    cov = {"_err": str(e)}
out = {"in_fund": rows, "not_in_fund": [x for x in codes if x not in rows],
       "lifecycle_cols": lcols if isinstance(lc, dict) and "_err" not in lc else lc,
       "lifecycle": lc, "coverage": cov,
       "coverage_cols": ccols if "_err" not in cov else None}
print(json.dumps(out, ensure_ascii=True, default=str))
