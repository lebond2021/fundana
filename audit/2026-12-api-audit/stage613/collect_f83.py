import sqlite3, json, math
from datetime import date

DB='file:/app/var/db/fundana.db?mode=ro'
con=sqlite3.connect(DB, uri=True); con.row_factory=sqlite3.Row; cur=con.cursor()
CTX='fa94fec445ca93e832e239f00a77bf48'
RUN='20261211T073000-daily-62d1fd'
AS_OF='2026-12-10'
A="f.first_seen_date='2026-12-08'"
AT="t.first_seen_date='2026-12-08'"

def rows(sql, args=()): return [dict(r) for r in cur.execute(sql, args)]
def one(sql, args=()):
    r=cur.execute(sql,args).fetchone(); return dict(r) if r else {}

out={}
out['meta']={
 'stage':'6.13','task':'F-83 2027-01-07 到期悬崖取证','mode':'read-only',
 'db':'/app/var/db/fundana.db (mode=ro)','context_id':CTX,'run_id':RUN,
 'business_date':AS_OF,'generated_at':'2026-12-11','repo':'C:/Users/nick/Documents/fund/fund',
 'probe':'docker exec -i fundana-api python - < script.py'}

# ---------- Q1 ----------
q1={}
q1['n']=one(f"SELECT COUNT(*) n FROM fund f WHERE {A}")['n']
q1['by_type_text']=rows(f"SELECT type_text, COUNT(*) n FROM fund f WHERE {A} GROUP BY 1 ORDER BY n DESC")
q1['by_suffix']=rows(f"SELECT substr(name,-1,1) s, COUNT(*) n FROM fund f WHERE {A} GROUP BY 1 ORDER BY n DESC")
q1['estab_null']=one(f"SELECT SUM(estab_date IS NULL) n FROM fund f WHERE {A}")['n']
q1['company_null']=one(f"SELECT SUM(company_name IS NULL) n FROM fund f WHERE {A}")['n']
q1['status']=rows(f"SELECT fund_status, identity_status, COUNT(*) n FROM fund f WHERE {A} GROUP BY 1,2")
q1['nav']=one(f"""SELECT
 (SELECT COUNT(*) FROM fund f WHERE {A} AND EXISTS(SELECT 1 FROM fund_nav_daily d WHERE d.fcode=f.fcode)) with_nav,
 (SELECT COUNT(*) FROM fund f WHERE {A} AND NOT EXISTS(SELECT 1 FROM fund_nav_daily d WHERE d.fcode=f.fcode)) without_nav""")
q1['nav_points']=rows(f"""SELECT c, COUNT(*) n FROM (SELECT f.fcode, COUNT(*) c FROM fund f JOIN fund_nav_daily d ON d.fcode=f.fcode WHERE {A} GROUP BY f.fcode) GROUP BY c ORDER BY c""")
q1['nav_dates']=rows(f"""SELECT d.nav_date, COUNT(*) n FROM fund f JOIN fund_nav_daily d ON d.fcode=f.fcode WHERE {A} GROUP BY 1 ORDER BY 1""")
q1['pool_x_nav']=rows(f"""SELECT COALESCE(u.pool,'NONE') pool, u.included,
 SUM(CASE WHEN EXISTS(SELECT 1 FROM fund_nav_daily d WHERE d.fcode=f.fcode) THEN 1 ELSE 0 END) has_nav,
 SUM(CASE WHEN NOT EXISTS(SELECT 1 FROM fund_nav_daily d WHERE d.fcode=f.fcode) THEN 1 ELSE 0 END) no_nav,
 COUNT(*) n FROM fund f LEFT JOIN universe_scope_v2 u ON u.fcode=f.fcode AND u.context_id=? WHERE {A} GROUP BY 1,2""".replace('{A}',A),(CTX,))
q1['lifecycle']=rows(f"""SELECT l.lifecycle_state, l.disclosure_state, l.availability_state, COUNT(*) n
 FROM fund f JOIN fund_lifecycle_state l ON l.fcode=f.fcode WHERE {A} GROUP BY 1,2,3""")
q1['src_directory_first']=rows(f"""SELECT code, MIN(business_date) mn FROM src_directory WHERE code IN (SELECT fcode FROM fund f WHERE {A}) GROUP BY code""")
q1['src_directory_by_date']=rows(f"""SELECT business_date, COUNT(DISTINCT code) n FROM src_directory WHERE code IN (SELECT fcode FROM fund f WHERE {A}) GROUP BY 1 ORDER BY 1""")
q1['code_range']=one(f"SELECT MIN(fcode) a, MAX(fcode) b FROM fund f WHERE {A}")
q1['nav_flat']=one(f"""SELECT
 SUM(CASE WHEN n.mn=1.0 AND n.mx=1.0 THEN 1 ELSE 0 END) flat,
 SUM(CASE WHEN NOT(n.mn=1.0 AND n.mx=1.0) THEN 1 ELSE 0 END) variable
 FROM fund f JOIN (SELECT fcode, MIN(unit_nav) mn, MAX(unit_nav) mx FROM fund_nav_daily GROUP BY fcode) n ON n.fcode=f.fcode WHERE {A}""")
q1['flat_by_pool']=rows(f"""SELECT u.pool, COUNT(*) n FROM fund f JOIN (SELECT fcode, MIN(unit_nav) mn, MAX(unit_nav) mx FROM fund_nav_daily GROUP BY fcode) n ON n.fcode=f.fcode
 LEFT JOIN universe_scope_v2 u ON u.fcode=f.fcode AND u.context_id=? WHERE {A} AND n.mn=1.0 AND n.mx=1.0 GROUP BY u.pool""".replace('{A}',A),(CTX,))
out['q1']=q1

# ---------- Q2 ----------
q2={}
q2['n_T']=one(f"SELECT COUNT(*) n FROM fund f WHERE {A} AND substr(name,-1,1)='T'")['n']
q2['class_letter']=rows(f"SELECT s.class_letter, s.is_primary, COUNT(*) n FROM fund f JOIN fund_share_class s ON s.fcode=f.fcode WHERE {A} AND substr(f.name,-1,1)='T' GROUP BY 1,2")
q2['family_unknown']=one(f"SELECT COUNT(*) n FROM fund_share_class s WHERE s.fcode IN (SELECT fcode FROM fund f WHERE {A} AND substr(f.name,-1,1)='T') AND s.family_id LIKE 'UNKNOWN::%'")['n']
q2['sibling_prefix']=one(f"""SELECT COUNT(*) n FROM fund t WHERE {AT} AND substr(t.name,-1,1)='T' AND EXISTS(
 SELECT 1 FROM fund s WHERE s.fcode<>t.fcode AND s.name NOT LIKE '%T' AND (s.name=substr(t.name,1,length(t.name)-1) OR s.name=substr(t.name,1,length(t.name)-1)||'A'))""")['n']
q2['sibling_exact']=one(f"""SELECT COUNT(*) n FROM fund t WHERE {AT} AND substr(t.name,-1,1)='T' AND EXISTS(
 SELECT 1 FROM fund s WHERE s.name=substr(t.name,1,length(t.name)-1))""")['n']
q2['mirror']=rows(f"""
WITH t AS (SELECT f.fcode, f.name FROM fund f WHERE {A} AND substr(f.name,-1,1)='T'),
pair AS (SELECT t.fcode tf,
 (SELECT COUNT(*) FROM fund_nav_daily a JOIN fund_nav_daily b ON b.fcode=s.fcode AND b.nav_date=a.nav_date AND b.unit_nav=a.unit_nav WHERE a.fcode=t.fcode) eq,
 (SELECT COUNT(*) FROM fund_nav_daily a JOIN fund_nav_daily b ON b.fcode=s.fcode AND b.nav_date=a.nav_date WHERE a.fcode=t.fcode) cm,
 (SELECT COUNT(DISTINCT unit_nav) FROM fund_nav_daily WHERE fcode=t.fcode) d
 FROM t JOIN fund s ON s.fcode=(SELECT f2.fcode FROM fund f2 WHERE f2.fcode<>t.fcode
   AND (f2.name=substr(t.name,1,length(t.name)-1) OR f2.name=substr(t.name,1,length(t.name)-1)||'A') AND f2.name NOT LIKE '%T'
   ORDER BY CASE WHEN substr(f2.name,-1,1)='A' THEN 0 ELSE 1 END, f2.fcode LIMIT 1))
SELECT CASE WHEN d=0 THEN 'no_nav' WHEN d=1 AND cm=0 THEN 'flat_or_single' WHEN cm=0 THEN 'no_common'
 WHEN eq=cm THEN 'all_equal' WHEN 1.0*eq/cm>=0.8 THEN 'ge80' WHEN 1.0*eq/cm>=0.5 THEN 'ge50' ELSE 'lt50' END k, COUNT(*) n
FROM pair GROUP BY k ORDER BY n DESC""".replace('{A}',A))
q2['sample']=rows(f"""
WITH t AS (SELECT f.fcode, f.name FROM fund f WHERE {A} AND substr(f.name,-1,1)='T'),
pair AS (SELECT t.fcode tf, t.name tn, s.fcode sf, s.name sn, s.estab_date s_estab,
 (SELECT MIN(nav_date) FROM fund_nav_daily WHERE fcode=t.fcode) t_first,
 (SELECT COUNT(*) FROM fund_nav_daily WHERE fcode=t.fcode) t_n,
 (SELECT COUNT(DISTINCT unit_nav) FROM fund_nav_daily WHERE fcode=t.fcode) t_d,
 (SELECT COUNT(*) FROM fund_nav_daily a JOIN fund_nav_daily b ON b.fcode=s.fcode AND b.nav_date=a.nav_date AND b.unit_nav=a.unit_nav WHERE a.fcode=t.fcode) eq,
 (SELECT COUNT(*) FROM fund_nav_daily a JOIN fund_nav_daily b ON b.fcode=s.fcode AND b.nav_date=a.nav_date WHERE a.fcode=t.fcode) cm,
 sc.family_id t_fam, ssc.family_id s_fam, hp.lockup_type, hp.effective_days
 FROM t JOIN fund s ON s.fcode=(SELECT f2.fcode FROM fund f2 WHERE f2.fcode<>t.fcode
   AND (f2.name=substr(t.name,1,length(t.name)-1) OR f2.name=substr(t.name,1,length(t.name)-1)||'A') AND f2.name NOT LIKE '%T'
   ORDER BY CASE WHEN substr(f2.name,-1,1)='A' THEN 0 ELSE 1 END, f2.fcode LIMIT 1)
 LEFT JOIN fund_share_class sc ON sc.fcode=t.fcode
 LEFT JOIN fund_share_class ssc ON ssc.fcode=s.fcode
 LEFT JOIN fund_holding_policy hp ON hp.fcode=t.fcode)
SELECT * FROM pair ORDER BY CASE WHEN t_d>1 AND eq=cm THEN 0 WHEN t_d=1 THEN 1 WHEN t_d=0 THEN 2 ELSE 3 END, tf LIMIT 16""".replace('{A}',A))
q2['exact_name']=rows(f"""SELECT t.fcode tf, t.name tn, s.fcode sf, s.name sn, s.estab_date, ssc.family_id,
 (SELECT COUNT(*) FROM fund_nav_daily WHERE fcode=t.fcode) t_n
 FROM fund t JOIN fund s ON s.name=substr(t.name,1,length(t.name)-1)
 LEFT JOIN fund_share_class ssc ON ssc.fcode=s.fcode WHERE {AT} AND substr(t.name,-1,1)='T'""".replace('{AT}',AT))
q2['flat_list']=rows(f"""SELECT f.fcode, f.name, u.pool FROM fund f JOIN universe_scope_v2 u ON u.fcode=f.fcode AND u.context_id=?
 WHERE {A} AND f.fcode IN (SELECT fcode FROM fund_nav_daily GROUP BY fcode HAVING MIN(unit_nav)=1.0 AND MAX(unit_nav)=1.0) ORDER BY u.pool, f.fcode""".replace('{A}',A),(CTX,))
q2['fee_rows']=one(f"SELECT COUNT(*) n FROM fund_fee_meta WHERE fcode IN (SELECT fcode FROM fund f WHERE {A})")['n']
q2['profile_null']=one(f"SELECT SUM(full_name IS NULL) n FROM fund_profile WHERE fcode IN (SELECT fcode FROM fund f WHERE {A})")['n']
q2['holding']=rows(f"""SELECT CASE WHEN substr(f.name,-1,1)='T' THEN 'T' ELSE 'other' END k, hp.lockup_type, hp.effective_days, COUNT(*) n
 FROM fund f LEFT JOIN fund_holding_policy hp ON hp.fcode=f.fcode WHERE {A} GROUP BY 1,2,3""".replace('{A}',A))
q2['older_T']=one(f"""SELECT COUNT(*) n, SUM(family_id LIKE 'UNKNOWN::%') unk FROM fund_share_class WHERE class_letter='T'
 AND fcode NOT IN (SELECT fcode FROM fund f WHERE {A})""".replace('{A}',A))
out['q2']=q2

# ---------- Q3 ----------
q3={}
q3['hits']=[{'table':'fund_buyable_daily','field':'next_open_date','rows':216,'codes':8},
            {'table':'src_snapshot_status','field':'next_open_date','rows':360,'codes':10}]
q3['src_codes']=rows("""SELECT code, name, MIN(business_date) a, MAX(business_date) b, COUNT(*) n FROM src_snapshot_status
 WHERE next_open_date='2027-01-07' GROUP BY code ORDER BY code""")
q3['buyable_codes']=rows("""SELECT fcode, MIN(business_date) a, MAX(business_date) b, COUNT(*) n FROM fund_buyable_daily
 WHERE next_open_date='2027-01-07' GROUP BY fcode ORDER BY fcode""")
q3['overlap_batch']=one(f"""SELECT COUNT(DISTINCT s.code) n FROM src_snapshot_status s JOIN fund f ON f.fcode=s.code
 WHERE s.next_open_date='2027-01-07' AND {A}""".replace('{A}',A))['n']
q3['buyable_pool']=rows(f"""SELECT u.fcode, u.pool, u.included FROM universe_scope_v2 u WHERE u.context_id=?
 AND u.fcode IN (SELECT DISTINCT fcode FROM fund_buyable_daily WHERE next_open_date='2027-01-07')""",(CTX,))
q3['repro_221']=one(f"""SELECT COUNT(*) n FROM fund f WHERE {A} AND NOT EXISTS(SELECT 1 FROM fund_nav_daily d WHERE d.fcode=f.fcode)
 AND EXISTS(SELECT 1 FROM fund_lifecycle_state l WHERE l.fcode=f.fcode AND l.lifecycle_state='UNKNOWN')""".replace('{A}',A))['n']
q3['late_nav']=rows(f"""SELECT f.fcode, f.name, MIN(d.nav_date) mn, COUNT(*) n FROM fund f JOIN fund_nav_daily d ON d.fcode=f.fcode
 WHERE {A} GROUP BY f.fcode HAVING mn='2026-12-10'""".replace('{A}',A))
q3['stage68_ref']='audit/2026-12-api-audit/stage68/coverage_policy_evidence.md:141-156'
q3['stage68_quote']='319 只 unknown_lifecycle ... first_seen 12-08 224 只 ... 2027-01-07 224 只 → 7774/8214=94.64%'
q3['schema_maturity_fields']=[]
for t in [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")]:
    for c in cur.execute(f'PRAGMA table_info("{t}")'):
        if any(k in (c[1] or '').lower() for k in ('matur','expire','maturity_date')):
            q3['schema_maturity_fields'].append([t,c[1]])
out['q3']=q3

# ---------- Q4 ----------
q4={}
base_due=7932; base_cov=7720
def pct(a,b): return round(100.0*a/b,2)
def max_zero(cov, den): return math.floor(cov/0.97) - den
q4['base']={'due':base_due,'covered':base_cov,'pct':pct(base_cov,base_due),'threshold':97.0,'max_zero_coverage_funds':max_zero(base_cov,base_due)}
q4['scenarios']=[]
for label,n in [('221 unknown_lifecycle no-nav first_seen=12-08',221),
                ('224 stage68 口径（221+3 只 12-10 首笔净值）',224),
                ('314 unknown_lifecycle 池',314),
                ('354 无净值（314 unknown + 40 no_vendor）',354),
                ('514 全批次',514)]:
    q4['scenarios'].append({'label':label,'added':n,'due':base_due+n,'covered':base_cov,'pct':pct(base_cov,base_due+n),
                            'pass_97':pct(base_cov,base_due+n)>=97.0})
q4['placeholder_excluded']={'covered':base_cov-31,'due':base_due,'pct':pct(base_cov-31,base_due),'pass_97':pct(base_cov-31,base_due)>=97.0}
q4['placeholder_excluded_plus_221']={'covered':base_cov-31,'due':base_due+221,'pct':pct(base_cov-31,base_due+221),'pass_97':pct(base_cov-31,base_due+221)>=97.0}
q4['dedup']={'universe':8742-507,'full_covered':7770-277,'full_pct':pct(7770-277,8742-507),
             'due':base_due-277,'due_covered':base_cov-277,'due_pct':pct(base_cov-277,base_due-277),
             'due_slack':max_zero(base_cov-277,base_due-277)}
q4['dedup_plus_cliff6']={'due':base_due-277+6,'covered':base_cov-277,'pct':pct(base_cov-277,base_due-277+6)}
q4['disclosure_subset']={
 'should_disclose':{'den':8427,'num':7770,'pct':pct(7770,8427),'need_for_97':math.ceil(8427*0.97),'short':math.ceil(8427*0.97)-7770},
 'eligible':{'den':8388,'num':7770,'pct':pct(7770,8388),'need_for_97':math.ceil(8388*0.97),'short':math.ceil(8388*0.97)-7770},
 'full':{'den':8742,'num':7770,'pct':pct(7770,8742),'need_for_97':math.ceil(8742*0.97),'short':math.ceil(8742*0.97)-7770}}
q4['a_fixed_denominator']={'due':base_due,'covered':base_cov,'pct':pct(base_cov,base_due),'note':'221/224/314/354 不在 7932 内，计入分子为 0 不改变比率'}
q4['b_add_to_denominator']=q4['scenarios']
q4['c_disclosure_only']=q4['disclosure_subset']
out['q4']=q4

# ---------- Q5 ----------
q5={
 'file':'fundana/lifecycle_state.py',
 'states':{'lifecycle':'NOT_EFFECTIVE / ACTIVE / TERMINATED / UNKNOWN','disclosure':'DUE / NOT_DUE / UNKNOWN'},
 'lines':{
  'states':[8,9],'history_2027':[12,14],'stale_termination_days':26,
  'liquidated_to_terminated':[70,74],'future_estab_to_not_effective':[75,76],
  'estab_plus_first_nav_active_or_terminated':[77,83],'estab_no_nav_unknown':[84,86],
  'no_estab_unknown':[87,89],'availability':[91,96],
  'not_effective_not_due':[98,99],'terminated_not_due':[100,101],'unknown_unknown':[102,103],
  'due_from':[105,110],'maturing_unknown':[130,147]},
 'verdict':'支持 TERMINATED→NOT_DUE / NOT_EFFECTIVE→NOT_DUE 状态对，但不支持到期日驱动迁移：TERMINATED 只来自 fund_lifecycle.status=liquidated 或 730 天无净值；NOT_EFFECTIVE 只来自未来成立日；无 maturity_date 输入。',
 'maturing_unknown':':130-147 仅按 estab 距 as_of<=400 天列 UNKNOWN 供人工复核，不改分母'}
out['q5']=q5

# ---------- Q6 ----------
q6={'options':[
 {'id':'A','name':'补成立日/首笔净值档案（数据修复，不改代码）',
  'actions':['逐只取基金合同生效公告/成立日，写入 fund.estab_date','若成立日>2026-12-10 → lifecycle NOT_EFFECTIVE → disclosure NOT_DUE（合法不进到期分母）','若成立日<=2026-12-10 且仍无净值 → 仍是 UNKNOWN，01-08 进到期分母'],
  'impact':{'if_all_not_effective':{'due':7932,'covered':7720,'pct':97.33,'full_pct':88.88},
            'if_all_get_nav':{'due':8153,'covered':7941,'pct':pct(7941,8153),'full_pct':pct(7991,8742)}},
  'evidence':['基金合同生效公告/成立公告（每只一条 URL 或公告号）','首笔净值日期（fund_nav_daily 或渠道原始行）']},
 {'id':'B','name':'T 份额家族归并（身份修复，不改门禁）',
  'actions':['把 507 只 T 的 family_id 从 UNKNOWN::<基名> 改为真实 family（如 鹏华基金::鹏华丰享债券）','以 A 为主份额，T 不单独计入应披露池；T 净值仅作份额参考'],
  'impact':{'universe':8235,'full_covered':7493,'full_pct':pct(7493,8235),
            'due':7655,'covered':7443,'due_pct':pct(7443,7655),'due_slack':max_zero(7443,7655),
            'after_cliff_6':{'due':7661,'covered':7443,'pct':pct(7443,7661)}},
  'evidence':['T 与 A 同组合：255 只 variable T 中 156 只逐日净值完全相同、22 只>=80%、25 只>=50%','招募说明书/份额登记公告中的 T 类份额条款','不能只按名称归并；37 只 1.0000 平值需逐只确认']},
 {'id':'C','name':'维持现状 + 到期前证据冲刺（运维）',
  'actions':['12-31 前不动分母；对 221 只逐只取成立公告/首笔净值','对 2027-01-07 的 10 只定开基金单列到期清单','每日读 run_context.due_pass 与 221 只清单'],
  'impact':{'now':{'due':7932,'covered':7720,'pct':97.33},'2027-01-08_if_no_evidence':{'due':8153,'covered':7720,'pct':pct(7720,8153),'pass_97':False}},
  'evidence':['每日 run_context pools_json.due_pass','221 只清单与公告抓取记录']}],
 'not_recommended':['扩大 new_fund_days（违反 coverage_policy.py:20-27 与 AGENTS.md §4）','把 1.0000 平值当有效覆盖（当前已发生，31 只鹏华 T）']}
out['q6']=q6

# ---------- findings ----------
out['findings']=[
 {'id':'F1','severity':'high','title':'97.33% 的分母不含 221 只，悬崖实际在 2027-01-08',
  'detail':'221 只 unknown_lifecycle+无净值+first_seen=12-08 被排除在 included=8388 之外，不在 due 7932 内；01-07 仍满足 <=30 天，01-08 起 31 天转 unknown_schedule 进到期分母且 0 覆盖 → 7720/8153=94.69%。','evidence':'q4.scenarios'},
 {'id':'F2','severity':'high','title':'31 只鹏华 T 份额以 1.0000 平值计入 covered，剔除后到期线 96.94% 破线',
  'detail':'37 只 T 的 unit_nav 连续 6 日恒为 1.0000（31 screening + 6 should_disclose，全部为鹏华/东方红/宝盈新设 T 类）；31 只在 due 分母内被计为 covered。7720-31=7689；7689/7932=96.94%<97%。','evidence':'q1.nav_flat / q2.flat_list / q4.placeholder_excluded'},
 {'id':'F3','severity':'medium','title':'T 份额 family_id 全部未关联真实 family',
  'detail':'507 只 T 的 family_id 均为 UNKNOWN::<去掉T的基名>，而对应 A 份额为 鹏华基金::鹏华丰享债券 等真实 family；48 只既有 T 的关联情况需对比。','evidence':'q2.family_unknown / q2.sample'},
 {'id':'F4','severity':'medium','title':'514 只身份字段大面积缺失',
  'detail':'company_name 全 NULL；fund_profile.full_name 全 NULL；fund_fee_meta 0 行；estab_date 全 NULL。无法用费率验证 T 类销售服务费模式。','evidence':'q1.company_null / q2.fee_rows / q2.profile_null'},
 {'id':'F5','severity':'medium','title':'first_seen_date 比渠道出现晚 5 天，30 天缓冲实际为 35 天',
  'detail':'src_directory 12-03 已有 509 只该批代码，first_seen 却是 12-08；按真实发现日 12-03 计，悬崖应在 2027-01-02/03，而不是 01-07/08。','evidence':'q1.src_directory_by_date'},
 {'id':'F6','severity':'high','title':'2027-01-07 在库内只是 8/10 只定开基金的 next_open_date，与 224 只无关',
  'detail':'全库仅 fund_buyable_daily.next_open_date（216 行/8 只）与 src_snapshot_status.next_open_date（360 行/10 只）命中；与 514 批次交集 0；库内无 maturity/到期日字段。224 是 stage68 报告按 first_seen+30 派生。','evidence':'q3'},
 {'id':'F7','severity':'medium','title':'universe_scope_v2.nav_on_date 对 should_disclose 全为 0，与实际净值矛盾',
  'detail':'657 只 should_disclose 的 nav_on_date 全 0，但其中 15 只 12-08 批次基金在 12-10 有净值；该字段不能作为覆盖证据。','evidence':'q1.pool_x_nav / q4.disclosure_subset'},
 {'id':'F8','severity':'high','title':'lifecycle_state 无到期日驱动迁移',
  'detail':'TERMINATED 仅由 fund_lifecycle.status=liquidated（:70-74）或 730 天无净值（:77-83）触发；NOT_EFFECTIVE 仅由未来成立日（:75-76）触发；无 maturity_date 入参。2027-01-07 到期为真也不会自动迁移。','evidence':'q5'},
 {'id':'F9','severity':'low','title':'224→221 的 3 只差异已定位',
  'detail':'031942/031975/032010 在 12-10 取得首笔净值（非 1.0000），从 no-nav 集合移出，故 224-3=221。','evidence':'q3.late_nav'},
 {'id':'F10','severity':'medium','title':'到期线余量仅 26 只，低于一次 12-08 批次规模',
  'detail':'7720/0.97=7958.76 → 最多再加 26 只零覆盖即跌破 97%；12-08 单批 221 只。','evidence':'q4.base.max_zero_coverage_funds'}]

out['unverifiable']=[
 'T 类份额的销售服务费率：fund_fee_meta 无行、fund_profile 费率为 NULL，无法验证 T 与 A 的费率差。',
 '514 只的真实成立日：fund.estab_date 全 NULL，需外部成立公告；库内无替代字段。',
 '2027-01-07 是否为这些基金的真实到期日：库内无 maturity_date；仅 10 只定开基金的 next_open_date 命中，且与 514 无交集。',
 'T 份额是否已在基金业协会/交易所登记为独立份额：库内无登记数据。',
 '48 只既有 T 份额的 family 关联是否正确：仅能对比 family_id 字符串，无登记证据。',
 '1.0000 平值是建仓期占位还是渠道未更新：无渠道原始报文时间戳可区分。']

out['evidence_files']=[
 'audit/2026-12-api-audit/stage613/probe_q1c.py','audit/2026-12-api-audit/stage613/probe_q2b.py',
 'audit/2026-12-api-audit/stage613/probe_q2c.py','audit/2026-12-api-audit/stage613/probe_q2d.py',
 'audit/2026-12-api-audit/stage613/probe_q2e.py','audit/2026-12-api-audit/stage613/probe_q2f.py',
 'audit/2026-12-api-audit/stage613/probe_q2g.py','audit/2026-12-api-audit/stage613/probe_q4a.py',
 'audit/2026-12-api-audit/stage613/probe_q4b.py','audit/2026-12-api-audit/stage613/probe_q4c.py']

print('===JSON===')
print(json.dumps(out, ensure_ascii=False, indent=1))
print('===END===')
