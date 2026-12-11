import sqlite3, json
con=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); con.row_factory=sqlite3.Row; cur=con.cursor()
codes=['029946','029947','029949','029951','029956','029964','029977','029999','030019','030021','030067','030068','030107','030110','031748','031972','031980','032437']
out=[]
for t in codes:
    r=cur.execute("SELECT fcode,name FROM fund WHERE fcode=?",(t,)).fetchone()
    base=r['name'][:-1]
    s=cur.execute("""SELECT fcode,name,estab_date FROM fund WHERE fcode<>? AND name NOT LIKE '%T'
      AND name LIKE ?||'%' AND length(name) BETWEEN length(?) AND length(?)+2
      ORDER BY CASE WHEN substr(name,-1,1)='A' THEN 0 ELSE 1 END, fcode LIMIT 1""",(t,base,base,base)).fetchone()
    tf=cur.execute("SELECT MIN(nav_date) a, COUNT(*) n FROM fund_nav_daily WHERE fcode=?",(t,)).fetchone()
    eq=cm=0
    if s:
        eq=cur.execute("SELECT COUNT(*) n FROM fund_nav_daily a JOIN fund_nav_daily b ON b.fcode=? AND b.nav_date=a.nav_date AND b.unit_nav=a.unit_nav WHERE a.fcode=?",(s['fcode'],t)).fetchone()['n']
        cm=cur.execute("SELECT COUNT(*) n FROM fund_nav_daily a JOIN fund_nav_daily b ON b.fcode=? AND b.nav_date=a.nav_date WHERE a.fcode=?",(s['fcode'],t)).fetchone()['n']
    def st(c):
        x=cur.execute("SELECT fee_pct,min_purchase,purchase_status,redemption_status FROM src_snapshot_status WHERE code=? ORDER BY business_date DESC, observed_at DESC LIMIT 1",(c,)).fetchone()
        return dict(x) if x else None
    out.append({'tf':t,'tn':r['name'],'sf':s['fcode'] if s else None,'sn':s['name'] if s else None,
      's_estab':s['estab_date'] if s else None,'t_first':tf['a'],'t_n':tf['n'],'eq':eq,'cm':cm,
      't_status':st(t),'s_status':st(s['fcode']) if s else None})
print(json.dumps(out,ensure_ascii=False,indent=1))
