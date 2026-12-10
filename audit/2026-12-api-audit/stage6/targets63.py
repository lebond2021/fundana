import json, sqlite3, os
HERE = os.path.dirname(os.path.abspath(__file__))
facts = json.load(open(os.path.join(HERE, "prod63.json"), encoding="utf-8"))
conn = sqlite3.connect(os.path.join(HERE, "shadow63.db")); conn.row_factory = sqlite3.Row
def q(s,*a): return [dict(r) for r in conn.execute(s,a)]
targets = ["213907","028480","028481","029576","029577"]
out = {"per_target": {}}
for c in targets:
    rows = q("SELECT nav_date, unit_nav, acc_nav, growth_pct, raw_sha256 FROM nav_obs_v2 WHERE code=? AND source_id='dj_nav' ORDER BY nav_date", c)
    canon = facts["canonical"].get(c)
    out["per_target"][c] = {
        "dj_rows": len(rows), "first": rows[0]["nav_date"] if rows else None,
        "last": rows[-1]["nav_date"] if rows else None,
        "nav_1208": next((r["unit_nav"] for r in rows if r["nav_date"]=="2026-12-08"), None),
        "acc_1208": next((r["acc_nav"] for r in rows if r["nav_date"]=="2026-12-08"), None),
        "distinct_values": len({r["unit_nav"] for r in rows}),
        "all_one": bool(rows) and all(abs(float(r["unit_nav"])-1.0) < 1e-9 for r in rows),
        "canonical_1208": (canon or {}).get("unit_nav"),
        "canonical_rows": len((facts["canonical_hist"].get(c) or {})),
    }
rows = q("SELECT nav_date,unit_nav FROM nav_obs_v2 WHERE code='000003' AND source_id='dj_nav' ORDER BY nav_date")
out["paging_proof"] = {"code": "000003", "rows": len(rows), "first": rows[0]["nav_date"], "last": rows[-1]["nav_date"],
                       "pages_needed_at_1000": (len(rows)+999)//1000,
                       "production_dj_nav_first_page_rows": 20}
# DJ coverage among screened sample (30 codes fetched single page) and TX coverage
sample = facts["codes"]["screening"][:30]
for src, tag in (("dj_nav","dj"), ("tx_jj","tx")):
    got = {r["code"] for r in q("SELECT DISTINCT code FROM nav_obs_v2 WHERE source_id=?", src)}
    covered = [c for c in sample if c in got]
    with_1208 = {r["code"] for r in q("SELECT DISTINCT code FROM nav_obs_v2 WHERE source_id=? AND nav_date='2026-12-08'", src)}
    out[tag + "_sample30"] = {"attempted": len(sample), "have_any": len(covered),
                              "have_1208": len([c for c in sample if c in with_1208])}
print(json.dumps(out, ensure_ascii=False, indent=2))
json.dump(out, open(os.path.join(HERE, "targets63.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
