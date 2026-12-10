import json, os
from pathlib import Path
from fundana.config import load_config
from fundana import db
from fundana.publish import pointer, guard
import importlib
verify_mod = importlib.import_module('fundana.publish.verify')

out = {}
cfg = load_config()
root = Path(cfg.report_root).resolve()
name = cfg.get("publish", "commit_pointer", default=".publication_current")
conn = db.connect(cfg)
out["uid"] = os.getuid()
out["report_root"] = str(root)
out["pointer_name"] = name
out["pointer_kind"] = pointer.kind(root, name)
cur = pointer.read(root, name)
out["current_target"] = str(cur.relative_to(root))
out["current_state"] = json.loads((root / "publication_state.json").read_text())
top = conn.execute("SELECT generation, publication_id, run_id, revision_path FROM publication ORDER BY generation DESC LIMIT 1").fetchone()
prev = conn.execute("SELECT generation, publication_id, run_id, revision_path FROM publication ORDER BY generation DESC LIMIT 1 OFFSET 1").fetchone()
out["db_top"] = dict(top)
out["db_prev"] = dict(prev)
out["verify_current_full"] = verify_mod.verify(cfg, full=True)
kind2 = pointer.write(root, name, prev["revision_path"])
out["pointer_after_rollback"] = {"kind": kind2, "target": str(pointer.read(root, name).relative_to(root))}
out["guard_vs_db_current_run93"] = guard.verify_committed(conn, cfg, top["run_id"], top["publication_id"])
out["verify_after_rollback_full"] = verify_mod.verify(cfg, full=True)
out["guard_vs_prev_run92"] = guard.verify_committed(conn, cfg, prev["run_id"], prev["publication_id"])
pointer.write(root, name, top["revision_path"])
out["restored_target"] = str(pointer.read(root, name).relative_to(root))
out["guard_after_restore"] = guard.verify_committed(conn, cfg, top["run_id"], top["publication_id"])
print(json.dumps(out, ensure_ascii=False, indent=1))