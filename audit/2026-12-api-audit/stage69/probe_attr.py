"""Stage 6.9 §9：Gen96→Gen97 榜单成员变化逐只归因（只读）。

gen96 run = 20261209T073753-screen-a6bbca（旧公式 2026.11.6 + 旧门禁）
gen97 run = 20261210T171730-screen-b1afd9（新公式 2026.12.1 + 双门禁）
两轮 screen_decision / screen_pick 都还在库里，可直接对照，不做重算。
"""
import json
import sqlite3

conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row

RUN96 = "20261209T073753-screen-a6bbca"
RUN97 = "20261210T171730-screen-b1afd9"


def q(sql, *a):
    return [dict(r) for r in conn.execute(sql, a)]


def picks(run):
    rows = q("SELECT board, rank, fcode, formal_score, stability_rank, confidence, rank_score"
             " FROM screen_pick WHERE run_id=? ORDER BY board, rank", run)
    out = {}
    for r in rows:
        out.setdefault(r["board"], []).append(r)
    return out


p96, p97 = picks(RUN96), picks(RUN97)
boards = sorted(set(p96) | set(p97))

def dec(run):
    rows = q("SELECT fcode, layer_reached, passed, reason_codes_json, scores_json,"
             " thresholds_json, style_code, confidence, risk_json, data_flags_json"
             " FROM screen_decision WHERE run_id=?", run)
    return {r["fcode"]: r for r in rows}

d96, d97 = dec(RUN96), dec(RUN97)

def brief(d):
    if not d:
        return None
    return {"layer": d["layer_reached"], "passed": d["passed"],
            "reasons": json.loads(d["reason_codes_json"] or "[]"),
            "style": d["style_code"], "confidence": d["confidence"],
            "scores": json.loads(d["scores_json"] or "{}"),
            "thresholds": json.loads(d["thresholds_json"] or "{}")}

out = {"runs": {"gen96": RUN96, "gen97": RUN97}, "boards": {}}
for b in boards:
    s96 = {r["fcode"]: r for r in p96.get(b, [])}
    s97 = {r["fcode"]: r for r in p97.get(b, [])}
    entered = sorted(set(s97) - set(s96))
    exited = sorted(set(s96) - set(s97))
    out["boards"][b] = {
        "n96": len(s96), "n97": len(s97),
        "entered": entered, "exited": exited,
        "entered_detail": [
            {"fcode": c, "rank97": s97[c]["rank"], "score97": s97[c]["formal_score"],
             "rank_score97": s97[c]["rank_score"],
             "in96_decision": brief(d96.get(c)), "in97_decision": brief(d97.get(c))}
            for c in entered],
        "exited_detail": [
            {"fcode": c, "rank96": s96[c]["rank"], "score96": s96[c]["formal_score"],
             "in96_decision": brief(d96.get(c)), "in97_decision": brief(d97.get(c))}
            for c in exited],
    }

# 失败原因分布（全池）
def reason_hist(d):
    h = {}
    for r in d.values():
        for code in json.loads(r["reason_codes_json"] or "[]"):
            h[code] = h.get(code, 0) + 1
    return dict(sorted(h.items(), key=lambda kv: -kv[1])[:40])

def layer_hist(d):
    h = {}
    for r in d.values():
        k = "%s/%s" % (r["layer_reached"], "pass" if r["passed"] else "fail")
        h[k] = h.get(k, 0) + 1
    return dict(sorted(h.items(), key=lambda kv: -kv[1]))

out["reason_hist96"] = reason_hist(d96)
out["reason_hist97"] = reason_hist(d97)
out["layer_hist96"] = layer_hist(d96)
out["layer_hist97"] = layer_hist(d97)

# watch 榜成员的主失败原因
watch97 = [r["fcode"] for r in p97.get("bond_watch", [])]
wh = {}
for c in watch97:
    for code in json.loads((d97.get(c) or {}).get("reason_codes_json") or "[]"):
        wh[code] = wh.get(code, 0) + 1
out["watch97_reasons"] = dict(sorted(wh.items(), key=lambda kv: -kv[1]))

# 指标快照分布（确认 12-08/12-09 是否都在）
out["metric_as_of"] = q("SELECT as_of, COUNT(*) n FROM fund_metric_daily GROUP BY as_of"
                        " ORDER BY as_of DESC LIMIT 6")
out["metric_contract"] = q("SELECT formula_contract, COUNT(*) n FROM fund_metric_daily"
                           " GROUP BY formula_contract")
out["invalid_cols"] = [r["name"] for r in conn.execute("PRAGMA table_info(fund_metric_invalid)")]
out["invalid_sample"] = q("SELECT * FROM fund_metric_invalid LIMIT 3")
inv_cols = [r["name"] for r in conn.execute("PRAGMA table_info(fund_metric_invalid)")]
if "reason" in inv_cols:
    out["invalid_reason"] = q("SELECT reason, COUNT(*) n FROM fund_metric_invalid"
                              " GROUP BY reason ORDER BY n DESC LIMIT 8")
elif "invalid_reason" in inv_cols:
    out["invalid_reason"] = q("SELECT invalid_reason AS reason, COUNT(*) n FROM fund_metric_invalid"
                              " GROUP BY invalid_reason ORDER BY n DESC LIMIT 8")
print(json.dumps(out, ensure_ascii=False, indent=1))
