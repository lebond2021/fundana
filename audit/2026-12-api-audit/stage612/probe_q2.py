
import sqlite3, json
from fundana.screen import engine as E
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
RUN = "20261211T073802-screen-2e8975"
bt = c.execute("SELECT board_trim_json FROM screen_run WHERE run_id=?", (RUN,)).fetchone()[0]
d = json.loads(bt)
print("top keys:", list(d.keys()))
for k, v in d.items():
    if isinstance(v, dict):
        print(k, "keys:", list(v.keys()), {kk: (len(vv) if isinstance(vv, list) else vv) for kk, vv in v.items() if not isinstance(vv, (dict,))})
        if "examples" in v: print("  examples:", v["examples"])
    elif isinstance(v, list):
        print(k, "list n=", len(v), v[:20])
    else:
        print(k, v)
print("--- quota matrix ---")
for args in [(137,16),(68,16),(33,11)]:
    s,e = args
    print(args, "coupled", E._formal_board_counts(s,e,320,0.25,mode="coupled"),
          "independent(50,20)", E._formal_board_counts(s,e,320,0.25,mode="independent",stable_target=50,enhanced_target=20),
          "independent(320)", E._formal_board_counts(s,e,320,0.25,mode="independent"))
