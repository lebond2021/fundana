
import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
CTX='0b52fa3767a4f30ace88b1caea24aaae'
codes=[r['fcode'] for r in c.execute("select fcode from universe_scope_v2 where context_id=? and pool='monitor' order by fcode",(CTX,))]
print('monitor codes', len(codes))
print('== fund_lifecycle_state ==')
for r in c.execute("select fcode,lifecycle_state,disclosure_state,availability_state,estab_date,first_nav_date,last_nav_date,obs_freq_days,evidence,checked_at from fund_lifecycle_state where fcode in (%s) order by estab_date, fcode"%','.join('?'*len(codes)), codes):
    print(dict(r))
print()
print('== fund table ==')
for r in c.execute("select fcode,name,estab_date,first_seen_date,fund_status,type_text from fund where fcode in (%s) order by fcode"%','.join('?'*len(codes)), codes):
    print(dict(r))
print()
print('== src_jbgk_profile latest ==')
for r in c.execute("select code,business_date,estab_date,name from src_jbgk_profile where code in (%s) and business_date=(select max(business_date) from src_jbgk_profile) order by code"%','.join('?'*len(codes)), codes):
    print(dict(r))
print()
print('== fund_lifecycle ==')
for r in c.execute("select fcode,status,effective_date,last_nav_date,reason,source from fund_lifecycle where fcode in (%s) order by fcode"%','.join('?'*len(codes)), codes):
    print(dict(r))
