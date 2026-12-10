import sys, traceback, time
sys.path.insert(0,'/app')
from fundana import config as cfgmod, db
from fundana.validate import cross as cross_mod
cfg = cfgmod.load_config(root='/app')
conn = db.connect(cfg)
print('journal', conn.execute('PRAGMA journal_mode').fetchone()[0],
      'busy', conn.execute('PRAGMA busy_timeout').fetchone()[0])
import os
p = str(cfg.db_path)
print('files', [(f, os.path.getsize(f)) for f in (p, p+'-wal', p+'-shm') if os.path.exists(f)])
t0=time.time()
try:
    cc = cross_mod.check_daily(conn, '2026-12-08', cfg, run_id='probe-cross', nav_as_of='2026-12-08')
    print('ok', {k: cc.get(k) for k in ('batch_id','written','mismatch','missing','date_shift_confirmed','date_shift_suspected')}, round(time.time()-t0,1))
except Exception as e:
    print('FAILED', type(e).__name__, e, round(time.time()-t0,1))
    traceback.print_exc()
print('files after', [(f, os.path.getsize(f)) for f in (p, p+'-wal', p+'-shm') if os.path.exists(f)])
