#!/bin/sh
# 容器入口：自检数据卷 -> 交给 fundana serve。
# 用 sh + exec，保证 PID 1 就是 python，docker stop 的 SIGTERM 能直接送达。
set -eu

root="${FUNDANA_ROOT:-/app}"
db="${root}/var/db/fundana.db"
host="${FUNDANA_HOST:-0.0.0.0}"
port="${FUNDANA_PORT:-8091}"

cd "${root}"

if [ ! -f "${db}" ]; then
    if [ "${FUNDANA_ALLOW_EMPTY:-0}" = "1" ]; then
        echo "[fundana] 空库启动：bootstrap --migrate"
        python -m fundana bootstrap --migrate
    else
        cat >&2 <<'EOF'
[fundana] 数据卷里还没有 var/db/fundana.db，拒绝启动。

  导入现有状态（推荐）：
    mkdir -p inbox
    # 把 state-YYYYMMDDTHHMMSS.part.* 与 manifest.json 放进 inbox/
    docker compose --profile init run --rm import

  或干脆起一个空库先跑通页面：
    FUNDANA_ALLOW_EMPTY=1 docker compose up -d
EOF
        exit 64
    fi
fi

echo "[fundana] serve on ${host}:${port} (root=${root})"
exec python -m fundana serve --host "${host}" --port "${port}"
