
import json, io
base = 'audit/2026-12-api-audit/stage615/'
d = json.load(open(base + 'forward_revision_reconciliation.json', encoding='utf-8'))
raw = json.load(open(base + '_fanout_proof_raw.json', encoding='utf-8'))
d['fanout_proof'] = raw
d['fanout_proof']['verdict'] = {
    'extra_rows_per_horizon': 5857,
    'extra_rows_total_x4': 23428,
    'dup_pairs_30d_matured': 2476,
    'dup_pairs_30d_matured_extra': 3959,
    'dup_pairs_30d_not_ready': 1531,
    'dup_pairs_30d_not_ready_extra': 1898,
    'gap_not_ready_formula': '1898 + 3*5857 = 19469',
    'root_cause': 'forward_member PK 含 matched_to，control_risk 同一 fcode 可被多个 formal 匹配；control_style 每对恒 1 行',
}
json.dump(d, open(base + 'forward_revision_reconciliation.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('merged keys:', len(d), 'bytes:', len(open(base+'forward_revision_reconciliation.json','rb').read()))
