import sqlite3, threading, time, sys
sys.path.insert(0,'/app')
from fundana import config as cfgmod, db
cfg = cfgmod.load_config(root='/app')
conn = db.connect(cfg)
path = str(cfg.db_path)
print('journal', conn.execute('PRAGMA journal_mode').fetchone()[0], 'path', path)
conn.execute("CREATE TABLE IF NOT EXISTS _lkt(x)"); conn.commit()

stop = threading.Event(); errs = []; beats = [0]
def beat():
    while not stop.wait(1.0):
        try:
            c = sqlite3.connect(path, timeout=10.0)
            c.execute('PRAGMA busy_timeout=10000')
            c.execute("UPDATE daily_lock SET heartbeat_at=? WHERE lock_name='daily'", ('x',))
            c.commit(); c.close(); beats[0] += 1
        except Exception as e:
            errs.append('beat:%s' % type(e).__name__)
t = threading.Thread(target=beat, daemon=True); t.start()

fails = 0; t0 = time.time(); rounds = 0
while time.time() - t0 < 20:
    rounds += 1
    try:
        conn.execute("BEGIN IMMEDIATE")
        for j in range(5000):
            conn.execute("INSERT INTO _lkt(x) VALUES(?)", (j,))
        conn.execute("DELETE FROM _lkt")
        conn.commit()
    except Exception as e:
        fails += 1; errs.append('main:%s' % e)
        try: conn.rollback()
        except Exception: pass
stop.set(); t.join(timeout=3)
print('rounds', rounds, 'main fails', fails, 'beats', beats[0], 'elapsed', round(time.time()-t0,1))
print('errors', errs[:6])
conn.close()
