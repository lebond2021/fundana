import sqlite3, json, os
root = "/reports"
dbp = "/data/db/fundana-backup-20261208T1320.db"
out = {}
ptr = os.path.join(root, ".publication_current")
out["pointer_is_symlink"] = os.path.islink(ptr)
out["pointer_target"] = os.readlink(ptr) if os.path.islink(ptr) else open(ptr).read().strip()
state = json.load(open(os.path.join(root, "publication_state.json")))
out["publication_state"] = state
rev = os.path.join(root, state["revision_path"])
out["state_revision_exists"] = os.path.isdir(rev)
man_path = os.path.join(rev, "validated.json")
out["validated_exists"] = os.path.isfile(man_path)
if out["validated_exists"]:
    man = json.load(open(man_path))
    out["validated"] = {"publication_id": man.get("publication_id"), "run_id": man.get("run_id"),
                        "counts": man.get("counts"), "schema_version": man.get("schema_version"),
                        "gate": (man.get("gate") or {}).get("status"),
                        "files": len(man.get("files") or [])}
    missing = [e["path"] for e in (man.get("files") or []) if not os.path.exists(os.path.join(rev, e["path"]))]
    out["validated_files_missing"] = len(missing)
    out["validated_files_missing_sample"] = missing[:5]
out["uid_gid"] = {}
for rel in [".", "publication_state.json", ".publication_current", state["revision_path"], os.path.join(state["revision_path"], "validated.json")]:
    fp = os.path.join(root, rel)
    try:
        st = os.lstat(fp)
        out["uid_gid"][rel] = [st.st_uid, st.st_gid, oct(st.st_mode & 0o777)]
    except OSError as e:
        out["uid_gid"][rel] = "ERR %s" % e
out["gen94_dir_in_restored_reports"] = os.path.isdir(os.path.join(root, "runs/20261208T132728-screen-4553f3"))
con = sqlite3.connect(f"file:{dbp}?mode=ro&immutable=1", uri=True)
cur = con.cursor()
rows = [dict(zip(["generation","publication_id","run_id","revision_path","created_at"], r))
        for r in cur.execute("SELECT generation, publication_id, run_id, revision_path, created_at FROM publication ORDER BY generation DESC LIMIT 3")]
out["db_publication_top"] = rows
out["db_gen94_present"] = any(r["generation"] == 94 for r in rows)
for r in rows:
    r["revision_dir_exists_in_reports"] = os.path.isdir(os.path.join(root, r["revision_path"]))
top = rows[0] if rows else None
if top:
    db_counts = {b: n for b, n in cur.execute("SELECT board, COUNT(*) FROM screen_pick WHERE run_id=? GROUP BY board", (top["run_id"],))}
    out["db_screen_pick_counts_top"] = db_counts
    if out["validated_exists"]:
        out["counts_match_db"] = (out["validated"]["counts"] or {}) == db_counts
print(json.dumps(out, ensure_ascii=False, indent=1))
