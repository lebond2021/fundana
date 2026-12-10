"""把 attr_raw.json 归因成可直接写进报告的结构（纯文件处理，不连库）。"""
import json
import sys
from collections import Counter, defaultdict

sys.stdout.reconfigure(encoding="utf-8")
RAW = "audit/2026-12-api-audit/stage69/attr_raw.json"
d = json.load(open(RAW, encoding="utf-8"))
boards = d["boards"]

BOARD_ORDER = ["bond_stable", "bond_enhanced", "bond_core", "bond_core10",
               "bond_long", "bond_watch", "bond_locked", "bond_rookie"]

def thresh_fail(dec):
    """从 thresholds_json 里挑出 pass=False 的条目，作为可解释的落选原因。"""
    if not dec:
        return []
    out = []
    for scope, items in (dec.get("thresholds") or {}).items():
        if not isinstance(items, dict):
            continue
        for key, v in items.items():
            if isinstance(v, dict) and v.get("pass") is False:
                out.append("%s.%s=%s(%s)" % (scope, key, v.get("value"),
                                             v.get("reason") or "fail"))
    return out

def row(board, code, detail, side):
    d96, d97 = detail.get("in96_decision"), detail.get("in97_decision")
    return {
        "board": board, "fcode": code, "side": side,
        "rank96": detail.get("rank96"), "rank97": detail.get("rank97"),
        "score96": detail.get("score96"), "score97": detail.get("score97"),
        "layer96": (d96 or {}).get("layer"), "passed96": (d96 or {}).get("passed"),
        "reasons96": (d96 or {}).get("reasons"),
        "layer97": (d97 or {}).get("layer"), "passed97": (d97 or {}).get("passed"),
        "reasons97": (d97 or {}).get("reasons"),
        "fail97": thresh_fail(d97), "fail96": thresh_fail(d96),
        "composite96": ((d96 or {}).get("scores") or {}).get("composite"),
        "composite97": ((d97 or {}).get("scores") or {}).get("composite"),
        "rank_score96": ((d96 or {}).get("scores") or {}).get("rank_score"),
        "rank_score97": ((d97 or {}).get("scores") or {}).get("rank_score"),
        "style": (d97 or {}).get("style") or (d96 or {}).get("style"),
    }

out = {"runs": d["runs"], "boards": {}, "moves": {}, "summary": {}}
for b in BOARD_ORDER:
    v = boards.get(b) or {"n96": 0, "n97": 0, "entered": [], "exited": [],
                          "entered_detail": [], "exited_detail": []}
    out["boards"][b] = {
        "n96": v["n96"], "n97": v["n97"],
        "entered": [row(b, x["fcode"], x, "in") for x in v["entered_detail"]],
        "exited": [row(b, x["fcode"], x, "out") for x in v["exited_detail"]],
    }

# 跨榜迁移：某榜退出者是否出现在另一榜的进入名单
entered_any = defaultdict(list)
for b, v in out["boards"].items():
    for r in v["entered"]:
        entered_any[r["fcode"]].append(b)
exited_any = defaultdict(list)
for b, v in out["boards"].items():
    for r in v["exited"]:
        exited_any[r["fcode"]].append(b)

out["moves"] = {
    code: {"from": exited_any[code], "to": entered_any[code]}
    for code in sorted(set(exited_any) & set(entered_any))
}

def tally(rows, key):
    c = Counter()
    for r in rows:
        for x in (r.get(key) or []):
            c[x] += 1
    return dict(c.most_common(12))

out["summary"] = {
    "stable_exits_moved": {r["fcode"]: out["moves"][r["fcode"]]
                           for r in out["boards"]["bond_stable"]["exited"]
                           if r["fcode"] in out["moves"]},
    "stable_exits_dropped": [r["fcode"] for r in out["boards"]["bond_stable"]["exited"]
                             if r["fcode"] not in out["moves"]],
    "stable_exit_reasons97": tally([r for r in out["boards"]["bond_stable"]["exited"]], "reasons97"),
    "stable_exit_fail97": tally([r for r in out["boards"]["bond_stable"]["exited"]], "fail97"),
    "enhanced_enter_reasons96": tally(out["boards"]["bond_enhanced"]["entered"], "reasons96"),
    "enhanced_enter_reasons97": tally(out["boards"]["bond_enhanced"]["entered"], "reasons97"),
    "long_enter_reasons96": tally(out["boards"]["bond_long"]["entered"], "reasons96"),
    "long_enter_layers96": Counter(r["layer96"] for r in out["boards"]["bond_long"]["entered"]),
    "watch_enter_reasons97": tally(out["boards"]["bond_watch"]["entered"], "reasons97"),
    "watch_exit_reasons97": tally(out["boards"]["bond_watch"]["exited"], "reasons97"),
    "core_enter_reasons97": tally(out["boards"]["bond_core"]["entered"], "reasons97"),
    "core_exit_reasons97": tally(out["boards"]["bond_core"]["exited"], "reasons97"),
    "reason_hist96": d["reason_hist96"],
    "reason_hist97": d["reason_hist97"],
    "layer_hist96": d["layer_hist96"],
    "layer_hist97": d["layer_hist97"],
    "watch97_reasons": d["watch97_reasons"],
}
out["summary"]["long_enter_layers96"] = dict(out["summary"]["long_enter_layers96"])
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
