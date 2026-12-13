# syntax=docker/dockerfile:1.7
# Fund-ANA 运行镜像
#
# 三条硬约束（配合 compose.yaml 使用）：
#   1. 代码进镜像，不 bind mount 源码 —— Windows 的 CRLF、权限位、符号链接都留在主机，
#      不会漏进 Linux 容器；
#   2. 运行期数据（var/、reports/）只放命名卷，主机不直接读写 SQLite；
#   3. 容器内路径全是 POSIX，符号链接、时区、大小写敏感都按 Linux 语义跑。
# 构建标识：镜像必须能回答"这是哪一版、哪个 commit"（F-17）。
# 不传也能构建，但 CI/发布必须传，否则无法追溯线上跑的是什么。
ARG GIT_SHA=unknown
ARG BUILD_VERSION=1.0.29
ARG BUILD_DATE=unknown

FROM python:3.12-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=Asia/Shanghai \
    LANG=C.UTF-8 \
    PYTHONIOENCODING=utf-8 \
    FUNDANA_ROOT=/app

# tzdata：slim 镜像没有 zoneinfo，Asia/Shanghai 会静默退化成 UTC（项目要求固定时区）；
# ca-certificates：采集阶段要访问 https 数据源。
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates tzdata \
 && rm -rf /var/lib/apt/lists/* \
 && ln -snf "/usr/share/zoneinfo/${TZ}" /etc/localtime \
 && printf '%s\n' "${TZ}" > /etc/timezone

ARG GIT_SHA
ARG BUILD_VERSION
ARG BUILD_DATE

LABEL org.opencontainers.image.title="fundana" \
      org.opencontainers.image.description="Fund-ANA 基金筛选与发布服务" \
      org.opencontainers.image.version="${BUILD_VERSION}" \
      org.opencontainers.image.revision="${GIT_SHA}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.source="fundana" \
      fundana.build.version="${BUILD_VERSION}" \
      fundana.build.git_sha="${GIT_SHA}"

WORKDIR /app

# 依赖单独成层：只改业务代码时不必重装依赖
COPY requirements.txt requirements-ci.txt ./
# zstandard 是运行期依赖：容器里也装，保证 state_bundle.py 在「有 zstd 命令行」和
# 「只有 python-zstandard」两种环境下行为一致。
# 构建机的出网质量不稳定：pypi 索引页与 files.pythonhosted.org 都可能读超时
# （ReadTimeoutError），前者表现为「from versions: none」，看起来像包不存在。
# 因此把索引做成构建参数：默认仍是官方 PyPI，慢链路可以显式换成镜像站，不写死在代码里。
ARG PIP_INDEX_URL=https://pypi.org/simple
RUN pip install --no-cache-dir --timeout 120 --retries 5 -i "${PIP_INDEX_URL}" \
        -r requirements.txt zstandard

COPY . .

# 构建期卫生门禁：.env / 私钥 / 审计报告 / 调试转储一旦进层就删不掉了，
# 所以在编译之前先卡一次（F-17）。
RUN python deploy/docker/hygiene.py --mode image --root /app

# Windows 签出会丢可执行位，这里显式赋权；数据目录交给非 root 用户
RUN chmod +x deploy/docker/entrypoint.sh \
 && python -m compileall -q fundana scripts \
 && mkdir -p var/db var/raw reports inbox \
 && useradd --uid 10001 --create-home --shell /usr/sbin/nologin fundana \
 && chown -R fundana:fundana /app/var /app/reports /app/inbox

USER fundana
EXPOSE 8091

HEALTHCHECK --interval=30s --timeout=6s --start-period=30s --retries=3 \
  CMD ["python", "deploy/docker/healthcheck.py"]

ENTRYPOINT ["/app/deploy/docker/entrypoint.sh"]
