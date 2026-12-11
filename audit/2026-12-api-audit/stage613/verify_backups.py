# -*- coding: utf-8 -*-
"""Stage 6.13 备份包只读校验：逐包列文件、校验 sha256（只读，不恢复、不修改）。"""
import hashlib, json, os, pathlib, sys, time

ROOT = pathlib.Path("C:/Users/nick/Documents/fund/fund/backups")

def sha256(p, chunk=8 << 20):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()

pkgs = []
for m in sorted(ROOT.rglob("manifest.json")):
    d = m.parent
    man = json.loads(m.read_text(encoding="utf-8"))
    arts = {a["name"]: a for a in man.get("artifacts") or []}
    files = []
    for f in sorted(d.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(d).as_posix()
        if rel == "manifest.json":
            continue
        st = f.stat()
        rec = {"path": rel, "bytes": st.st_size, "mtime": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(st.st_mtime))}
        if rel in arts:
            rec["manifest_bytes"] = arts[rel].get("bytes")
            rec["manifest_sha256"] = arts[rel].get("sha256")
            rec["size_match"] = rec["bytes"] == arts[rel].get("bytes")
            t0 = time.time()
            got = sha256(f)
            rec["sha256"] = got
            rec["sha_match"] = got == arts[rel].get("sha256")
            rec["hash_s"] = round(time.time() - t0, 1)
        files.append(rec)
    marker = d / "PROTECTED"
    db = man.get("db") or {}
    pkgs.append({
        "package_dir": d.relative_to(ROOT).as_posix(),
        "manifest_path": m.relative_to(ROOT).as_posix(),
        "created_at": man.get("created_at"),
        "valid": man.get("valid"),
        "protected_marker": marker.is_file(),
        "protected_marker_text": marker.read_text(encoding="utf-8", errors="ignore").strip() if marker.is_file() else None,
        "manifest_protected_field": man.get("protected"),
        "schema_version": db.get("schema_version"),
        "generation": db.get("generation"),
        "publication_id": db.get("publication_id"),
        "publication_status": db.get("publication_status"),
        "nav_as_of": db.get("nav_as_of"),
        "nav_rows": db.get("nav_rows"),
        "funds": db.get("funds"),
        "quick_check": db.get("quick_check"),
        "manifest_total_bytes": man.get("total_bytes"),
        "artifact_names": sorted(arts),
        "has_raw_tar": "raw.tar.gz" in arts or (d / "raw.tar.gz").is_file(),
        "image": (man.get("app") or {}).get("image"),
        "image_id": (man.get("app") or {}).get("image_id"),
        "files": files,
    })
print(json.dumps({"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "packages": pkgs}, ensure_ascii=False, indent=1))
