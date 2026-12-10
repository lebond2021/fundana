
import sqlite3, json, os, pathlib
c = sqlite3.connect('/app/var/db/fundana.db'); c.row_factory = sqlite3.Row
def cols(t): return [r[1] for r in c.execute("PRAGMA table_info(%s)" % t)]
for t in ('publication','publication_attempt','screen_run','run','run_context','universe_scope','nav_gap_queue'):
    try: print(t, cols(t))
    except Exception as e: print(t, 'ERR', e)
