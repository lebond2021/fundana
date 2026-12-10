import json
from fundana import db, lock as lock_mod
from fundana.config import load_config
cfg = load_config(); conn = db.connect(cfg)
print(json.dumps(lock_mod.holder(conn, lock_mod.DAILY_LOCK), ensure_ascii=False, default=str))
print(json.dumps([dict(r) for r in conn.execute("SELECT action, owner, at FROM daily_lock_event ORDER BY rowid DESC LIMIT 4")], ensure_ascii=False, default=str))
