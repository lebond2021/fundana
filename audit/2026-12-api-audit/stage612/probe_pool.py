
# -*- coding: utf-8 -*-
"""榜单名额模式取证：coupled vs independent 成员集合（只读）。"""
import sqlite3, json
from collections import Counter
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
RUN = "20261211T073802-screen-2e8975"
rows = [dict(r) for r in c.execute(
    "SELECT fcode,style_code,scores_json FROM screen_decision WHERE run_id=? AND layer_reached='L9'", (RUN,))]
print("L9 n", len(rows), "styles", dict(Counter(r["style_code"] for r in rows)))
print("scores keys", list(json.loads(rows[0]["scores_json"] or "{}").keys())[:30])
STABLE = {"bond_pure", "bond_short", "bond_credit", "bond_index", "bond_rate"}
ENH = {"bond_primary_enhanced", "bond_secondary_enhanced", "bond_convertible"}
def sc(r, k):
    try: return float(json.loads(r["scores_json"] or "{}").get(k) or 0)
    except Exception: return 0.0
rows.sort(key=lambda r: (-sc(r, "rank_score"), -sc(r, "formal_score"), -sc(r, "composite"), r["fcode"]))
sp = [r for r in rows if r["style_code"] in STABLE]
ep = [r for r in rows if r["style_code"] in ENH]
print("stable pool", len(sp), "enh pool", len(ep), dict(Counter(r["style_code"] for r in ep)))
json.dump({"stable_pool": len(sp), "enh_pool": len(ep),
           "stable_order": [r["fcode"] for r in sp], "enh_order": [r["fcode"] for r in ep]},
          open("/tmp/pool.json", "w"))
