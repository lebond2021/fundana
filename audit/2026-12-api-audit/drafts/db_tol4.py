import sqlite3
con = sqlite3.connect("/app/var/db/fundana.db")
for fcode, va, vb in (("720003",1.8749,1.8809),("690002",1.3917,1.3847),("890011",1.1018,1.1046),("960029",1.226,1.227)):
    print("==", fcode, "check", va, vb)
    for r in con.execute("""select nav_date, unit_nav, nav_source, growth_pct from fund_nav_daily
     where fcode=? and nav_date>='2026-11-28' order by nav_date desc limit 6""", (fcode,)):
        print("   ", r)
    for r in con.execute("""select business_date, value_a, value_b, delta_abs, delta_rel, status from nav_cross_check
     where fcode=? and field='unit_nav' and source_a='em_status_snapshot' order by business_date desc limit 4""", (fcode,)):
        print("   chk", r)
