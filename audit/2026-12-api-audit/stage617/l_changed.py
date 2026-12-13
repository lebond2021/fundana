
import sqlite3, json, sys
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
CTX='0b52fa3767a4f30ace88b1caea24aaae'; CUR='9ec61966c473f7ebc7192d269c5f2f62'
def scope(ctx):
    return {r['fcode']: dict(r) for r in c.execute("select fcode,pool,reason,included,lifecycle_state,disclosure_expected,nav_on_date,estab_date from universe_scope_v2 where context_id=?",(ctx,))}
a=scope(CTX); b=scope(CUR)
changed=[k for k in a if k in b and (a[k]['pool'],a[k]['included'],a[k]['lifecycle_state'],a[k]['reason'])!=(b[k]['pool'],b[k]['included'],b[k]['lifecycle_state'],b[k]['reason'])]
print('changed', len(changed))
fund={r['fcode']:dict(r) for r in c.execute("select fcode,name,estab_date,first_seen_date,fund_status from fund")}
nav={r['fcode']:dict(r) for r in c.execute("select fcode,count(*) n,max(nav_date) l from fund_nav_daily group by fcode")}
lc={r['fcode']:dict(r) for r in c.execute("select fcode,lifecycle_state,disclosure_state,availability_state,estab_date,evidence,checked_at from fund_lifecycle_state")}
lcy={r['fcode']:dict(r) for r in c.execute("select fcode,status,effective_date,last_nav_date,reason,source from fund_lifecycle")}
out=[]
for k in sorted(changed):
    out.append({'fcode':k,'name':fund.get(k,{}).get('name'),
      'frozen_pool':a[k]['pool'],'frozen_reason':a[k]['reason'],'frozen_included':a[k]['included'],'frozen_lc':a[k]['lifecycle_state'],
      'cur_pool':b[k]['pool'],'cur_reason':b[k]['reason'],'cur_included':b[k]['included'],'cur_lc':b[k]['lifecycle_state'],
      'fund_estab':fund.get(k,{}).get('estab_date'),'first_seen':fund.get(k,{}).get('first_seen_date'),
      'nav_rows':(nav.get(k) or {}).get('n',0),'nav_last':(nav.get(k) or {}).get('l'),
      'lc_state_row':(lc.get(k) or {}).get('lifecycle_state'),'lc_avail':(lc.get(k) or {}).get('availability_state'),
      'lc_evidence':(lc.get(k) or {}).get('evidence'),'lc_checked':(lc.get(k) or {}).get('checked_at'),
      'lifecycle_row':lcy.get(k)})
json.dump(out, open('/tmp/l_changed.json','w'), ensure_ascii=False)
from collections import Counter
print('transition:', Counter([(o['frozen_pool'],o['cur_pool']) for o in out]))
print('cur reason:', Counter([o['cur_reason'] for o in out]))
print('lc_state_row:', Counter([str(o['lc_state_row']) for o in out]))
print('nav rows dist:', Counter([o['nav_rows']>0 for o in out]))
