
import sqlite3, json, statistics as st, random
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
cohorts = list(c.execute("SELECT cohort_id, run_id, business_date FROM forward_cohort WHERE is_revision=0 ORDER BY business_date"))
style = {(r["run_id"], r["fcode"]): r["style_code"] for r in c.execute("SELECT run_id, fcode, style_code FROM screen_run_input")}
obs = {}
for r in c.execute("SELECT cohort_id, fcode, status, total_return_pct FROM forward_observation WHERE horizon_days=30 AND status='matured'"):
    obs.setdefault(r["cohort_id"], []).append(dict(r))
boards = {}
for r in c.execute("SELECT run_id, board, fcode FROM screen_pick"):
    boards.setdefault((r["run_id"], r["board"]), set()).add(r["fcode"])
rng = random.Random(20261211)
res = {}
for ch in cohorts:
    o = [x for x in (obs.get(ch["cohort_id"]) or []) if x["total_return_pct"] is not None]
    if len(o) < 100: continue
    by_style = {}
    for x in o:
        sc = style.get((ch["run_id"], x["fcode"]))
        if sc: by_style.setdefault(sc, []).append(x["total_return_pct"])
    for (run_id, board), members in boards.items():
        if run_id != ch["run_id"]: continue
        sel = [x for x in o if x["fcode"] in members]
        if len(sel) < 3: continue
        m = st.mean([x["total_return_pct"] for x in sel])
        # 同风格等权（按成员所在风格分布）
        same = {}
        for x in sel:
            sc = style.get((ch["run_id"], x["fcode"]))
            if sc and sc in by_style: same[sc] = by_style[sc]
        style_mean = st.mean([st.mean(v) for v in same.values()]) if same else None
        # 随机同数量对照
        draws = []
        for _ in range(200):
            draws.append(st.mean([x["total_return_pct"] for x in rng.sample(o, len(sel))]))
        pct = sum(1 for d in draws if d < m) / len(draws)
        res.setdefault(board, {"cohorts": 0, "n": 0, "mean_sum": 0.0, "style_sum": 0.0, "style_n": 0,
                               "pct_sum": 0.0, "pct_n": 0})
        b = res[board]; b["cohorts"] += 1; b["n"] += len(sel); b["mean_sum"] += m * len(sel)
        if style_mean is not None: b["style_sum"] += style_mean * len(sel); b["style_n"] += len(sel)
        b["pct_sum"] += pct; b["pct_n"] += 1
out = {}
for k, b in res.items():
    out[k] = {"cohorts": b["cohorts"], "obs": b["n"],
              "mean_pct": round(b["mean_sum"] / b["n"], 4) if b["n"] else None,
              "same_style_mean_pct": round(b["style_sum"] / b["style_n"], 4) if b["style_n"] else None,
              "vs_style_pp": round(b["mean_sum"] / b["n"] - b["style_sum"] / b["style_n"], 4) if b["style_n"] else None,
              "random_percentile_avg": round(b["pct_sum"] / b["pct_n"], 3) if b["pct_n"] else None}
print(json.dumps(out, ensure_ascii=False, indent=1))
