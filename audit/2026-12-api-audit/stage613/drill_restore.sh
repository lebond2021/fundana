#!/usr/bin/env bash
set -u
cd /c/Users/nick/Documents/fund/fund
PKG=/backups/20261211T1535-stage613-drill/20261211T153326-stage613-drill
docker volume rm -f fundana-var-drill fundana-reports-drill >/dev/null 2>&1
docker volume create fundana-var-drill >/dev/null
docker volume create fundana-reports-drill >/dev/null
START=$(date +%s)
echo "[drill] restore start $(date -Iseconds)"
docker run --rm --user 0 -e TZ=Asia/Shanghai   -v fundana-var-drill:/app/var -v fundana-reports-drill:/app/reports   -v C:/Users/nick/Documents/fund/fund/backups:/backups   --entrypoint python fundana:1.0.20 -m fundana backup --restore "$PKG" --target /app > /tmp_drill_restore.json 2>&1
RC=$?
END=$(date +%s)
echo "[drill] restore rc=$RC elapsed=$((END-START))s"
tail -40 /tmp_drill_restore.json
