
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(s,a=()): return conn.execute(s,a).fetchall()
cur="20261209T073753-screen-a6bbca"
for fc in ("000015","002632","013492","018137"):
    r=q("SELECT metric_json, coverage_json, scores_json, metric_flags_json FROM screen_run_input WHERE run_id=? AND fcode=?",(cur,fc))
    if not r: print(fc,"no input row"); continue
    mj=json.loads(r[0]["metric_json"] or "{}")
    print("==",fc,"windows:",sorted(mj.keys()))
    for w,v in mj.items():
        if isinstance(v,dict):
            print("   ",w, {k:v.get(k) for k in ("n_obs","years","annual","annual_dec","positive_ratio_pct","non_negative_ratio_pct","positive","non_negative") if k in v})
    print("   coverage:", json.dumps(json.loads(r[0]["coverage_json"] or "{}"), ensure_ascii=False)[:300])
