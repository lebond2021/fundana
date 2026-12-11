#!/usr/bin/env bash
# Stage 6.13 资源台账：before/after 同口径快照
set -u
cd /c/Users/nick/Documents/fund/fund
PYBIN=.venv/Scripts/python.exe
LABEL="${1:-snapshot}"
OUT=audit/2026-12-api-audit/stage613/resource_ledger_${LABEL}.json
IMG=fundana:1.0.20
TS=$(date -Iseconds)
DISK_TOTAL=$(df -B1 /c | tail -1 | awk '{print $2}')
DISK=$(df -B1 /c | tail -1 | awk '{print $4}')
IMGS=$(docker images --format '{{.Repository}}:{{.Tag}}|{{.ID}}|{{.Size}}' | grep -E '^fundana:' | tr '
' ';' || true)
IMGS_ALL=$(docker images -q | wc -l)
VOLS=$(docker volume ls --format '{{.Name}}|{{.Driver}}' | grep -E 'fundana|drill' | tr '
' ';' || true)
CTRS=$(docker ps -a --format '{{.Names}}|{{.Image}}|{{.Status}}' | grep -E 'fundana|drill' | tr '
' ';' || true)
SYSDF=$(docker system df --format '{{.Type}}|{{.TotalCount}}|{{.Size}}|{{.Reclaimable}}' 2>/dev/null | tr '
' ';' || true)
BUILD_CACHE=$(docker system df -v 2>/dev/null | awk '/^Build cache usage|^Build cache/ {print $NF}' | head -1)
BU=$(du -sb backups 2>/dev/null | awk '{print $1}'); if [ -z "$BU" ]; then BU=0; fi
AUD=$(du -sb audit 2>/dev/null | awk '{print $1}'); if [ -z "$AUD" ]; then AUD=0; fi
VAR=$(docker run --rm -v fundana-var:/app/var:ro --entrypoint sh $IMG -c 'du -sb /app/var 2>/dev/null | cut -f1' 2>/dev/null)
REP=$(docker run --rm -v fundana-reports:/app/reports:ro --entrypoint sh $IMG -c 'du -sb /app/reports 2>/dev/null | cut -f1' 2>/dev/null)
DBSZ=$(docker run --rm -v fundana-var:/app/var:ro --entrypoint sh $IMG -c 'ls -l /app/var/db | awk "{s+=$5} END {print s}"' 2>/dev/null)
DRILL_VAR=$(docker run --rm -v fundana-var-drill:/d:ro --entrypoint sh $IMG -c 'du -sb /d 2>/dev/null | cut -f1' 2>/dev/null)
DRILL_REP=$(docker run --rm -v fundana-reports-drill:/d:ro --entrypoint sh $IMG -c 'du -sb /d 2>/dev/null | cut -f1' 2>/dev/null)
WT=$(git status --porcelain | wc -l)
PKGS=$($PYBIN - "$PWD/backups" <<'PY'
import json, os, sys
root = sys.argv[1]
out = []
for d, dirs, files in os.walk(root):
    if "manifest.json" in files:
        p = os.path.join(d, "manifest.json")
        try:
            m = json.load(open(p, encoding="utf-8"))
        except Exception as exc:
            out.append({"path": d, "error": str(exc)})
            continue
        db = m.get("db") or {}
        arts = m.get("artifacts") or {}
        out.append({
            "path": os.path.relpath(d, root).replace("\\", "/"),
            "bytes": m.get("total_bytes"),
            "created_at": m.get("created_at"),
            "schema": (db.get("schema_version") or "").split("_")[0],
            "generation": db.get("generation"),
            "valid": m.get("valid"),
            "protected": bool(m.get("protected")) or os.path.exists(os.path.join(d, "PROTECTED")),
            "includes_raw": bool(m.get("includes_raw")) or ("raw.tar.gz" in arts) or bool((m.get("paths") or {}).get("raw")),
            "has_reports": "reports.tar.gz" in arts,
            "label": m.get("label"),
        })
print(json.dumps(out, ensure_ascii=False))
PY
)
$PYBIN - "$OUT" "$TS" "$DISK_TOTAL" "$DISK" "$IMGS" "$IMGS_ALL" "$VOLS" "$CTRS" "$SYSDF" "$BUILD_CACHE" "$BU" "$AUD" "$VAR" "$REP" "$DBSZ" "$DRILL_VAR" "$DRILL_REP" "$WT" "$PKGS" "$LABEL" <<'PY'
import json, sys
(out, ts, total, free, imgs, imgs_all, vols, ctrs, sysdf, bcache, bu, aud, var, rep, dbsz,
 drill_var, drill_rep, wt, pkgs, label) = sys.argv[1:]
def num(x):
    try: return int(x)
    except Exception: return None
doc = {
    "label": label, "captured_at": ts,
    "host_disk_total_bytes": num(total), "host_free_bytes": num(free),
    "fundana_images": [x for x in imgs.split(";") if x],
    "all_image_ids": num(imgs_all),
    "fundana_volumes": [x for x in vols.split(";") if x],
    "fundana_containers": [x for x in ctrs.split(";") if x],
    "docker_system_df": [x for x in sysdf.split(";") if x],
    "build_cache": bcache,
    "backups_bytes": num(bu), "audit_bytes": num(aud),
    "var_bytes": num(var), "reports_bytes": num(rep), "db_files_bytes": num(dbsz),
    "drill_var_bytes": num(drill_var), "drill_reports_bytes": num(drill_rep),
    "worktree_changes": num(wt),
    "backup_packages": json.loads(pkgs),
}
json.dump(doc, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps({k: doc[k] for k in ("label","host_free_bytes","backups_bytes","audit_bytes","var_bytes","reports_bytes","drill_var_bytes","worktree_changes")}, ensure_ascii=False))
print("packages:", len(doc["backup_packages"]))
PY
