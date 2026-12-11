
import sqlite3
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
print("screen_decision cols:",[d[1] for d in c.execute("PRAGMA table_info(screen_decision)")])
print("screen_pick cols:",[d[1] for d in c.execute("PRAGMA table_info(screen_pick)")])
RUN="20261211T073802-screen-2e8975"
print("decision rows:",c.execute("SELECT count(*) FROM screen_decision WHERE run_id=?",(RUN,)).fetchone()[0])
print("layer:",[tuple(r) for r in c.execute("SELECT layer_reached,count(*) FROM screen_decision WHERE run_id=? GROUP BY 1",(RUN,))])
print("passed:",[tuple(r) for r in c.execute("SELECT passed,count(*) FROM screen_decision WHERE run_id=? GROUP BY 1",(RUN,))])
print("boards:",[tuple(r) for r in c.execute("SELECT board,count(*) FROM screen_pick WHERE run_id=? GROUP BY 1",(RUN,))])
