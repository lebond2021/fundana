import sqlite3, json, hashlib
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
q=lambda s,*a: [dict(r) for r in c.execute(s,a)]
ctx = q("SELECT * FROM run_context_v2 ORDER BY business_date DESC, created_at DESC LIMIT 1")[0]
nav_as_of = ctx["nav_as_of"] or ctx["business_date"]
out = {"business_date": ctx["business_date"], "nav_as_of": nav_as_of,
       "context_id": ctx["context_id"], "universe": ctx["universe_size"],
       "covered": ctx["covered_on_as_of"], "coverage_pct": ctx["coverage_pct"]}
scope = q("SELECT fcode, included, reason, pool FROM universe_scope_v2 WHERE context_id=?", ctx["context_id"])
out["scope_counts"] = {}
for r in scope:
    k = r["pool"] or ("included" if r["included"] else str(r["reason"]))
    out["scope_counts"][k] = out["scope_counts"].get(k,0)+1
screening = [r["fcode"] for r in scope if r["pool"]=="screening" or (r["included"] and not r["pool"])]
def pick(codes, n, seed):
    return sorted(codes, key=lambda x: hashlib.sha256((seed+"|"+x).encode()).hexdigest())[:n]
out["codes"] = {
  "screening": pick(screening, 120, "stage63"),
  "missing_on_as_of": pick([r["fcode"] for r in scope if r["pool"]=="should_disclose"], 30, "stage63"),
  "never_nav": pick([r["fcode"] for r in scope if r["reason"]=="no_nav_never"], 20, "stage63"),
  "new_fund": pick([r["fcode"] for r in scope if r["reason"]=="discovered_today"], 10, "stage63"),
}
targets = ["213907","028480","028481","029576","029577"]
meta = {r["fcode"]: r for r in q("SELECT fcode,name,type_text,estab_date,first_seen_date,fund_status FROM fund WHERE fcode IN (%s)" % ",".join("?"*len(targets)), *targets)}
out["dj_targets"] = meta
allc = sorted({x for v in out["codes"].values() for x in v} | set(targets))
rows = q("SELECT fcode, nav_date, unit_nav, acc_nav, nav_source FROM fund_nav_daily WHERE nav_date=? AND fcode IN (%s)" % ",".join("?"*len(allc)), nav_as_of, *allc)
out["canonical"] = {r["fcode"]: r for r in rows}
rows2 = q("SELECT fcode, nav_date, unit_nav FROM fund_nav_daily WHERE nav_date>=date(?,'-7 day') AND fcode IN (%s)" % ",".join("?"*len(allc)), nav_as_of, *allc)
hist = {}
for r in rows2: hist.setdefault(r["fcode"], {})[r["nav_date"]] = r["unit_nav"]
out["canonical_hist"] = hist
print(json.dumps(out, ensure_ascii=False))
