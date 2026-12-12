
import json, sqlite3
from fundana.config import load_config
from fundana import universe as uni

cfg = load_config()
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row

ctxs = ['fb1f4b9a9d294d31010faafceec68d6b', '0b52fa3767a4f30ace88b1caea24aaae']
pools = uni.build_pools(c, cfg, '2026-12-11')
cur = {m['fcode']: m for m in pools['members']}
cur_incl = {m['fcode'] for m in pools['members'] if m.get('included')}
print('current recompute: members=%d included=%d should_disclose=%s' % (
    len(cur), len(cur_incl), pools.get('should_disclose_size')))
print('pool sizes:', {k: (v if not isinstance(v, (list, dict)) else len(v)) for k, v in pools.items() if k in ('should_disclose_size','screening_size','monitor_size')})

for ctx in ctxs:
    rows = [dict(r) for r in c.execute("SELECT fcode, included, reason, pool, estab_date, first_nav_date, last_nav_date, nav_on_date FROM universe_scope_v2 WHERE context_id=?", (ctx,))]
    frozen = {r['fcode'] for r in rows if r['included']}
    print('\n=== ctx', ctx[:12], 'frozen_included', len(frozen), 'rows', len(rows))
    added = sorted(cur_incl - frozen)
    removed = sorted(frozen - cur_incl)
    print('added', len(added), 'removed', len(removed))
    reason_add = {}
    for code in added:
        m = cur.get(code) or {}
        reason_add[(m.get('reason'), m.get('pool'))] = reason_add.get((m.get('reason'), m.get('pool')), 0) + 1
    reason_rem = {}
    for code in removed:
        m = cur.get(code) or {}
        reason_rem[(m.get('reason'), m.get('pool'))] = reason_rem.get((m.get('reason'), m.get('pool')), 0) + 1
    print('added reasons', reason_add)
    print('removed reasons', reason_rem)
    print('added sample', added[:30])
    print('removed sample', removed[:30])
    detail = []
    for code in added[:40]:
        m = cur.get(code) or {}
        detail.append({'fcode': code, 'side': 'added', 'reason': m.get('reason'), 'pool': m.get('pool'),
                       'estab': m.get('estab_date'), 'first_nav': m.get('first_nav_date'), 'last_nav': m.get('last_nav_date'),
                       'nav_on_date': m.get('nav_on_date')})
    for code in removed[:40]:
        m = cur.get(code) or {}
        detail.append({'fcode': code, 'side': 'removed', 'reason': m.get('reason'), 'pool': m.get('pool'),
                       'estab': m.get('estab_date'), 'first_nav': m.get('first_nav_date'), 'last_nav': m.get('last_nav_date'),
                       'nav_on_date': m.get('nav_on_date')})
    print(json.dumps(detail, ensure_ascii=False, indent=1))
