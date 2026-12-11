
# -*- coding: utf-8 -*-
"""P0 F-80 恢复能力：容器内实况（只读）。"""
import sqlite3, os, json, glob, datetime
DB = '/app/var/db/fundana.db'
c = sqlite3.connect('file:' + DB + '?mode=ro', uri=True)
c.row_factory = sqlite3.Row
mig = [dict(r) for r in c.execute("SELECT * FROM schema_migration ORDER BY rowid")]
cols = [d[1] for d in c.execute("PRAGMA table_info(schema_migration)")]
tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
st = os.stat(DB)
out = {
 "db_path": DB, "db_bytes": st.st_size, "db_mtime": datetime.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
 "wal_bytes": os.path.getsize(DB + '-wal') if os.path.exists(DB + '-wal') else 0,
 "shm_bytes": os.path.getsize(DB + '-shm') if os.path.exists(DB + '-shm') else 0,
 "var_db_dir": [{"name": os.path.basename(p), "bytes": os.path.getsize(p)} for p in sorted(glob.glob('/app/var/db/*')) if os.path.isfile(p)],
 "schema_migration_columns": cols,
 "migration_count": len(mig),
 "migration_latest": mig[-1] if mig else None,
 "migration_last6": mig[-6:],
 "tables": len(tables),
 "table_names": tables,
 "has_fund_lifecycle_state": 'fund_lifecycle_state' in tables,
 "lifecycle_rows": c.execute("SELECT count(*) FROM fund_lifecycle_state").fetchone()[0] if 'fund_lifecycle_state' in tables else None,
 "corporate_action_rows": c.execute("SELECT count(*) FROM fund_corporate_action").fetchone()[0] if 'fund_corporate_action' in tables else None,
 "disk": {},
}
for line in open('/proc/mounts'):
    pass
try:
    sv = os.statvfs('/app/var')
    out["disk"] = {"total_gb": round(sv.f_blocks*sv.f_frsize/1e9,1), "free_gb": round(sv.f_bavail*sv.f_frsize/1e9,1)}
except Exception as e:
    out["disk"] = {"error": str(e)}
out["quick_check"] = "skipped(8.7GB, 只读容器内耗时过长)"
print(json.dumps(out, ensure_ascii=False, indent=1))
