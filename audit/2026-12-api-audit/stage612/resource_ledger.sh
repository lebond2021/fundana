set -e
cd /c/Users/nick/Documents/fund/fund
OUT=audit/2026-12-api-audit/stage612/resource_ledger.json
TS=$(date -Iseconds)
DISK=$(df -B1 /c | tail -1 | awk '{print $4}')
IMGS=$(docker images --format '{{.Repository}}:{{.Tag}} {{.ID}} {{.Size}}' | grep -E '^fundana:' | tr '\n' ';' || true)
IMGS_ALL=$(docker images -q | wc -l)
VOLS=$(docker volume ls --format '{{.Name}}' | grep fundana | tr '\n' ';' || true)
CTRS=$(docker ps -a --format '{{.Names}}={{.Image}}' | grep fundana | tr '\n' ';' || true)
SYSDF=$(docker system df --format '{{.Type}}:{{.TotalCount}}:{{.Size}}:{{.Reclaimable}}' 2>/dev/null | tr '\n' ';' || true)
BU=$(du -sb backups 2>/dev/null | awk '{print $1}'); if [ -z "$BU" ]; then BU=0; fi
AUD=$(du -sb audit 2>/dev/null | awk '{print $1}'); if [ -z "$AUD" ]; then AUD=0; fi
VAR=$(docker run --rm -v fundana-var:/app/var:ro --entrypoint sh fundana:1.0.19 -c 'du -sb /app/var 2>/dev/null | cut -f1')
REP=$(docker run --rm -v fundana-reports:/app/reports:ro --entrypoint sh fundana:1.0.19 -c 'du -sb /app/reports 2>/dev/null | cut -f1')
DBSZ=$(docker run --rm -v fundana-var:/app/var:ro --entrypoint sh fundana:1.0.19 -c 'ls -l /app/var/db | awk "{s+=\$5} END {print s}"')
WT=$(git status --porcelain | wc -l)
printf '{"captured_at":"%s","host_free_bytes":%s,"fundana_images":"%s","all_image_tags":%s,"fundana_volumes":"%s","fundana_containers":"%s","docker_system_df":"%s","backups_bytes":%s,"audit_bytes":%s,"var_bytes":%s,"reports_bytes":%s,"db_files_bytes":%s,"worktree_changes":%s}\n' "$TS" "$DISK" "$IMGS" "$IMGS_ALL" "$VOLS" "$CTRS" "$SYSDF" "$BU" "$AUD" "$VAR" "$REP" "$DBSZ" "$WT" > $OUT
cat $OUT