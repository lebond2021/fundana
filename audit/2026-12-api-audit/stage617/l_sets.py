
import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
CTX='0b52fa3767a4f30ace88b1caea24aaae'
CUR='9ec61966c473f7ebc7192d269c5f2f62'
ASOF='2026-12-11'

def rows(sql, args=()):
    return [dict(r) for r in c.execute(sql, args)]

# universe scope for frozen + current
frozen = {r['fcode']: r for r in rows("select * from universe_scope_v2 where context_id=?", (CTX,))}
cur = {r['fcode']: r for r in rows("select * from universe_scope_v2 where context_id=?", (CUR,))}
print('frozen', len(frozen), 'cur', len(cur), file=__import__('sys').stderr)

new_codes = sorted(set(cur) - set(frozen))
gone_codes = sorted(set(frozen) - set(cur))
print('new', len(new_codes), 'gone', len(gone_codes), file=__import__('sys').stderr)

# fund + jbgk + nav facts
allcodes = sorted(set(frozen) | set(cur))
fund = {r['fcode']: r for r in rows("select fcode,name,estab_date,first_seen_date,fund_status,type_text from fund")}
jbgk = {}
for r in rows("select code,estab_date,business_date from src_jbgk_profile where business_date=(select max(business_date) from src_jbgk_profile)"):
    jbgk[r['code']] = r['estab_date']
navcnt = {r['fcode']: r for r in rows("select fcode, count(*) n, min(nav_date) f, max(nav_date) l from fund_nav_daily group by fcode")}
lcs = {r['fcode']: r for r in rows("select fcode,lifecycle_state,disclosure_state,availability_state,estab_date,first_nav_date,last_nav_date,evidence from fund_lifecycle_state")}

out = {
 'frozen_scope': {'context': CTX, 'n': len(frozen)},
 'current_scope': {'context': CUR, 'n': len(cur)},
 'new_members': [], 'dropped_members': [],
}
for k in new_codes:
    r=cur[k]; f=fund.get(k) or {}; n=navcnt.get(k) or {}
    out['new_members'].append({'fcode':k,'name':f.get('name'),'pool':r['pool'],'reason':r['reason'],
        'lifecycle_state':r['lifecycle_state'],'disclosure_expected':r['disclosure_expected'],
        'included':r['included'],'fund_estab':f.get('estab_date'),'jbgk_estab':jbgk.get(k),
        'first_seen':f.get('first_seen_date'),'nav_rows':n.get('n',0),'nav_last':n.get('l'),
        'lc_state':(lcs.get(k) or {}).get('lifecycle_state')})
for k in gone_codes:
    r=frozen[k]; f=fund.get(k) or {}
    out['dropped_members'].append({'fcode':k,'name':f.get('name'),'pool':r['pool'],'reason':r['reason'],
        'lifecycle_state':r['lifecycle_state'],'fund_estab':f.get('estab_date'),'jbgk_estab':jbgk.get(k)})

# pool key lists (frozen)
for pool in ('pending','unknown','should_disclose','screening','lifecycle','monitor','stale'):
    lst=[]
    for k,r in frozen.items():
        if r['pool']!=pool: continue
        f=fund.get(k) or {}; n=navcnt.get(k) or {}
        lst.append({'fcode':k,'name':f.get('name'),'reason':r['reason'],'lifecycle_state':r['lifecycle_state'],
            'included':r['included'],'fund_estab':f.get('estab_date'),'jbgk_estab':jbgk.get(k),
            'first_seen':f.get('first_seen_date'),'nav_rows':n.get('n',0),'nav_last':n.get('l'),
            'scope_nav_on_date':r['nav_on_date']})
    out['pool_'+pool]=lst

json.dump(out, open('/tmp/l_sets.json','w'), ensure_ascii=False)
print('written', file=__import__('sys').stderr)
