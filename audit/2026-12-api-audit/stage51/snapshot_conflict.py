import sys, sqlite3, threading, time, traceback
sys.path.insert(0,'/app')
from fundana import config as cfgmod, db
from fundana.validate import cross as cross_mod
cfg = cfgmod.load_config(root='/app')
conn = db.connect(cfg)
path = str(cfg.db_path)
stop = threading.Event(); beats=[0]
def beat():
    while not stop.wait(2.0):
        try:
            c = sqlite3.connect(path, timeout=10.0)
            c.execute('PRAGMA busy_timeout=10000')
            c.execute("UPDATE daily_lock SET heartbeat_at=? WHERE lock_name='daily'", ('hb',))
            c.commit(); c.close(); beats[0]+=1
        except Exception as e:
            print('beat err', type(e).__name__)
t=threading.Thread(target=beat, daemon=True); t.start()
t0=time.time()
try:
    cc = cross_mod.check_daily(conn, '2026-12-08', cfg, run_id='probe-cross2', nav_as_of='2026-12-08')
    print('ok', cc.get('written'), round(time.time()-t0,1), 'beats', beats[0])
except Exception as e:
    print('FAILED', type(e).__name__, e, round(time.time()-t0,1), 'beats', beats[0])
stop.set()
