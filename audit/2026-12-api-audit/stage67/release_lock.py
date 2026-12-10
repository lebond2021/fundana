import json
from fundana import db, lock as lock_mod
from fundana.config import load_config
cfg = load_config()
conn = db.connect(cfg)
print("before:", json.dumps(lock_mod.holder(conn, lock_mod.DAILY_LOCK), ensure_ascii=False, default=str))
ok = lock_mod.force_release(conn, lock_mod.DAILY_LOCK, note="stage67 nav-fuse leak (Lease.release missing)")
print("force_release:", ok)
print("after:", json.dumps(lock_mod.holder(conn, lock_mod.DAILY_LOCK), ensure_ascii=False, default=str))
