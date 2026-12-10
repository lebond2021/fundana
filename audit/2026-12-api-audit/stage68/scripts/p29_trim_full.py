
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
cur="20261209T073753-screen-a6bbca"
row=conn.execute("SELECT board_trim_json FROM screen_run WHERE run_id=?",(cur,)).fetchone()
j=json.loads(row["board_trim_json"] or "{}")
for k,v in j.items():
    print(k, "n=", v.get("n"), "boards=", v.get("boards"), "ex=", v.get("examples",[])[:5])
