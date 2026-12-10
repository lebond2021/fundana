import json, os, importlib
from pathlib import Path
from fundana.config import load_config
from fundana import db
from fundana.publish import pointer, guard
out = {}
cfg = load_config()
root = Path(cfg.report_root).resolve()
name = cfg.get("publish", "commit_pointer", default=".publication_current")
conn = db.connect(cfg)
top = conn.execute("SELECT generation, publication_id, run_id, revision_path, created_at FROM publication ORDER BY generation DESC LIMIT 1").fetchone()
prev = conn.execute("SELECT generation, publication_id, run_id, revision_path, created_at FROM publication ORDER BY generation DESC LIMIT 1 OFFSET 1").fetchone()
state_path = root / "publication_state.json"
orig_state = state_path.read_text(encoding="utf-8")
try:
    pointer.write(root, name, prev["revision_path"])
    man = json.loads((root / prev["revision_path"] / "validated.json").read_text(encoding="utf-8"))
    new_state = {"generation": prev["generation"], "publication_id": prev["publication_id"],
                 "run_id": prev["run_id"], "revision_path": prev["revision_path"],
                 "schema_version": 1, "committed_at": prev["created_at"],
                 "file_count": len(man.get("files") or [])}
    state_path.write_text(json.dumps(new_state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out["state_rewritten_to"] = new_state
    out["guard_pointer_state_synced_but_db_not"] = guard.verify_committed(conn, cfg, prev["run_id"], prev["publication_id"])
finally:
    state_path.write_text(orig_state, encoding="utf-8")
    pointer.write(root, name, top["revision_path"])
    out["restored_pointer"] = str(pointer.read(root, name).relative_to(root))
    out["guard_after_restore"] = guard.verify_committed(conn, cfg, top["run_id"], top["publication_id"])
print(json.dumps(out, ensure_ascii=False, indent=1))
