
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
print("family members:",[tuple(r) for r in c.execute("SELECT fcode,class_letter,is_primary FROM fund_share_class WHERE family_id='鹏扬基金::鹏扬淳旭债券'")])
for run in ("20261211T073802-screen-2e8975","20261210T171730-screen-b1afd9","20261209T213912-screen-4f437f"):
    rows=[tuple(r) for r in c.execute("SELECT board,rank,fcode FROM screen_pick WHERE run_id=? AND fcode IN ('020060','020061')",(run,))]
    print(run, rows)
# family dup across boards in current run
q="""SELECT s.family_id, group_concat(p.board||':'||p.fcode) FROM screen_pick p
 JOIN fund_share_class s ON s.fcode=p.fcode WHERE p.run_id=?
 GROUP BY s.family_id HAVING count(DISTINCT p.board)>1"""
print("cross-board families (current):",[tuple(r) for r in c.execute(q,("20261211T073802-screen-2e8975",))])
print("cross-board families (prev):",[tuple(r) for r in c.execute(q,("20261209T213912-screen-4f437f",))])
# pick rank for 020060
print("020060 core rank:",[tuple(r) for r in c.execute("SELECT board,rank FROM screen_pick WHERE run_id='20261211T073802-screen-2e8975' AND fcode='020060'")])
