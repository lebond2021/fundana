# -*- coding: utf-8 -*-
"""D-69 双榜独立配额：Gen97 回放（只读）。

输入：生产库屏幕 run 20261210T171730-screen-b1afd9 的 screen_pick / screen_run.board_trim_json
      + 工作树 f2259cc 的 _formal_board_counts 真实实现（PYTHONPATH=/repo）。
输出：pre-trim 候选数、coupled/independent 各目标下的截取数量、成员进出、特征对比。
"""
import json
import sqlite3
import statistics as st

from fundana.screen import engine as E

RUN = "20261210T171730-screen-b1afd9"
DB = "file:/app/var/db/fundana.db?mode=ro"

conn = sqlite3.connect(DB, uri=True)
conn.row_factory = sqlite3.Row

picks = {}
for r in conn.execute("SELECT board, rank, fcode, formal_score, rank_score FROM screen_pick "
                      "WHERE run_id=? ORDER BY board, rank", (RUN,)):
    picks.setdefault(r["board"], []).append(dict(r))

trim = json.loads(conn.execute("SELECT board_trim_json FROM screen_run WHERE run_id=?", (RUN,)).fetchone()[0] or "{}")
stable_trim = trim.get("formal_target_trim", {})
trim_by_board = stable_trim.get("boards", {})
trim_examples = stable_trim.get("examples", [])

pub_stable = len(picks.get("bond_stable", []))
pub_enh = len(picks.get("bond_enhanced", []))
pre_stable = pub_stable + int(trim_by_board.get("bond_stable", 0))
pre_enh = pub_enh + int(trim_by_board.get("bond_enhanced", 0))

TARGET = 320
RATIO = 0.25

def counts(mode, st_t=None, en_t=None):
    return E._formal_board_counts(pre_stable, pre_enh, TARGET, RATIO, mode=mode,
                                  stable_target=st_t, enhanced_target=en_t)

scenarios = {
    "coupled_production": counts("coupled"),
    "independent_50_20": counts("independent", 50, 20),
    "independent_40_20": counts("independent", 40, 20),
    "independent_320_320": counts("independent", 320, 320),
}

def dec(code):
    row = conn.execute("SELECT style_code, layer_reached, passed, scores_json, confidence "
                       "FROM screen_decision WHERE run_id=? AND fcode=?", (RUN, code)).fetchone()
    if not row:
        return None
    sc = json.loads(row["scores_json"] or "{}")
    return {"fcode": code, "style": row["style_code"], "layer": row["layer_reached"],
            "composite": sc.get("composite"), "rank_score": sc.get("rank_score"),
            "formal_score": sc.get("formal_score"), "confidence": row["confidence"]}

pub_stable_codes = [p["fcode"] for p in picks.get("bond_stable", [])]
new_cap = scenarios["independent_50_20"][0] - pub_stable
added = trim_examples[:max(0, new_cap)]
remaining_examples = trim_examples[max(0, new_cap):]

def fam_map(codes):
    q = "SELECT fcode, family_id FROM fund_share_class WHERE fcode IN (%s)" % ",".join("?" * len(codes))
    return {r["fcode"]: r["family_id"] for r in conn.execute(q, codes)}

fam_pub = fam_map(pub_stable_codes) if pub_stable_codes else {}
fam_add = fam_map(added) if added else {}
overlap = sorted({c for c in added if fam_add.get(c) and fam_add.get(c) in set(fam_pub.values())})

pub_stats = [dec(c) for c in pub_stable_codes]
add_stats = [dec(c) for c in added]
pub_stats = [x for x in pub_stats if x]
add_stats = [x for x in add_stats if x]

def summarize(rows, label):
    comp = [r["composite"] for r in rows if isinstance(r["composite"], (int, float))]
    rs = [r["rank_score"] for r in rows if isinstance(r["rank_score"], (int, float))]
    styles = {}
    for r in rows:
        styles[r["style"]] = styles.get(r["style"], 0) + 1
    return {"label": label, "n": len(rows),
            "composite_min": round(min(comp), 4) if comp else None,
            "composite_median": round(st.median(comp), 4) if comp else None,
            "composite_max": round(max(comp), 4) if comp else None,
            "rank_score_min": round(min(rs), 4) if rs else None,
            "rank_score_median": round(st.median(rs), 4) if rs else None,
            "rank_score_max": round(max(rs), 4) if rs else None,
            "styles": dict(sorted(styles.items(), key=lambda kv: -kv[1]))}

out = {
    "run_id": RUN,
    "pre_trim": {"bond_stable": pre_stable, "bond_enhanced": pre_enh,
                 "trim_counts": trim_by_board, "trim_examples_n": len(trim_examples)},
    "published": {"bond_stable": pub_stable, "bond_enhanced": pub_enh},
    "quota_function": {"target": TARGET, "ratio": RATIO, "scenarios": scenarios},
    "quota_note": "trim examples 只保留前 20 条，因此 added 列表在需要 >20 只时无法从产物完整还原",
    "stable_added_under_50": added,
    "stable_added_removed_examples": remaining_examples,
    "enhanced_added_under_20": [],  # pre_enh == 11，未触顶，无新增
    "family_overlap_with_published": overlap,
    "published_stable_summary": summarize(pub_stats, "published_stable"),
    "added_stable_summary": summarize(add_stats, "added_17"),
}
print(json.dumps(out, ensure_ascii=False, indent=2))
