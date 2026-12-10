import sqlite3, json, sys, os
p = sys.argv[1]
con = sqlite3.connect(f"file:{p}?mode=ro&immutable=1", uri=True)
cur = con.cursor()
raw_root = "/data/raw/sha256"
rows = cur.execute("SELECT source_id, key, last_raw_sha256 FROM source_state WHERE last_raw_sha256 IS NOT NULL AND last_raw_sha256 <> ''").fetchall()
total = len(rows)
missing_obj = []
missing_file = []
ok = 0
for sid, key, sha in rows:
    in_obj = cur.execute("SELECT 1 FROM raw_object WHERE sha256=?", (sha,)).fetchone() is not None
    fpath = os.path.join(raw_root, sha[:2], sha + ".gz")
    in_file = os.path.exists(fpath)
    if not in_obj:
        missing_obj.append({"source_id": sid, "key": key, "sha256": sha, "file_exists": in_file})
    if not in_file:
        missing_file.append({"source_id": sid, "key": key, "sha256": sha, "obj_exists": in_obj})
    if in_obj and in_file:
        ok += 1
out = {
  "source_state_with_raw": total,
  "both_ok": ok,
  "missing_in_raw_object": len(missing_obj),
  "missing_in_raw_file": len(missing_file),
  "missing_obj_samples": missing_obj[:8],
  "missing_file_samples": missing_file[:8],
  "raw_object_total": cur.execute("SELECT COUNT(*) FROM raw_object").fetchone()[0],
  "raw_files_on_disk": sum(len(f) for _,_,f in os.walk(raw_root)),
}
print(json.dumps(out, ensure_ascii=False, indent=1))
