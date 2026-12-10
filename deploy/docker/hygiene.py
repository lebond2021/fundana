"""镜像卫生检查（F-17）：构建前/构建中都能跑。

第四阶段发现镜像里躺着 .env、audit/ 报告、r.json/r2.json 这类本不该发布的东西。
问题不在于它们多占几 MB，而在于：一旦 .env 里哪天写了真凭据，它就会跟着镜像
被推到任何能 docker pull 的地方，而镜像层是删不掉的 —— 只能重建 + 轮换。

两种模式：
  --mode context  （默认）构建前扫构建上下文，按 .dockerignore 语义跳过忽略项
  --mode image   镜像内扫 /app，确认没有任何被忽略的文件漏进来

输出 JSON，有问题退出码 1，直接卡住 CI/手工构建。
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

# 绝对不允许出现在镜像里的文件名/后缀
FORBIDDEN_NAMES = {".env", ".env.local", ".env.prod", ".env.production", "id_rsa", "id_ed25519"}
FORBIDDEN_SUFFIX = (".pem", ".key", ".p12", ".pfx", ".db", ".sqlite", ".sqlite3")
# 不该随镜像发布的内容目录（报告、审计、调试转储）
FORBIDDEN_DIRS = ("audit", "backup", "inbox", "personal", ".git", ".venv", "node_modules")

# 凭据样式的字符串：只在"会进镜像"的文件里检查
SECRET_PATTERNS = [
    (re.compile(r"(?i)\b(api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token)\b\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{16,}"), "api_key_like"),
    (re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"), "private_key_block"),
    (re.compile(r"\bBearer\s+[A-Za-z0-9\-_\.]{20,}"), "bearer_token"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "aws_access_key"),
    (re.compile(r"\bghp_[A-Za-z0-9]{30,}\b"), "github_token"),
]
# 这些文件天然含示例/占位，不按凭据处理
SECRET_SCAN_EXEMPT_SUFFIX = (".md", ".json", ".csv", ".html", ".txt")
SCAN_MAX_BYTES = 2 << 20


def load_dockerignore(root: Path) -> list[str]:
    path = root / ".dockerignore"
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        out.append(line.rstrip("/"))
    return out


def _ignored(rel: str, patterns: list[str]) -> bool:
    """简化版 .dockerignore：目录前缀命中即忽略，其余按 fnmatch 匹配。"""
    parts = rel.split("/")
    for pat in patterns:
        if pat.startswith("!"):
            continue
        if "/" in pat:
            if fnmatch.fnmatch(rel, pat):
                return True
        else:
            if any(fnmatch.fnmatch(p, pat) for p in parts):
                return True
    return False


def _walk(root: Path, patterns: list[str]):
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = os.path.relpath(dirpath, root).replace(os.sep, "/")
        if rel_dir == ".":
            rel_dir = ""
        dirnames[:] = [d for d in dirnames
                       if not _ignored((rel_dir + "/" + d).lstrip("/"), patterns)]
        for fn in filenames:
            rel = (rel_dir + "/" + fn).lstrip("/")
            if _ignored(rel, patterns):
                continue
            yield Path(dirpath) / fn, rel


def check_context(root: Path) -> dict[str, Any]:
    patterns = load_dockerignore(root)
    problems: list[str] = []
    warnings: list[str] = []
    scanned = 0
    for path, rel in _walk(root, patterns):
        scanned += 1
        name = path.name
        if name in FORBIDDEN_NAMES:
            problems.append("forbidden_file: %s" % rel)
        if name.lower().endswith(FORBIDDEN_SUFFIX):
            problems.append("forbidden_suffix: %s" % rel)
        top = rel.split("/")[0]
        if top in FORBIDDEN_DIRS and rel != "deploy/docker/README.md":
            problems.append("forbidden_dir: %s" % rel)
        if path.stat().st_size <= SCAN_MAX_BYTES and not name.lower().endswith(SECRET_SCAN_EXEMPT_SUFFIX):
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for rx, tag in SECRET_PATTERNS:
                if rx.search(text):
                    problems.append("secret_like[%s]: %s" % (tag, rel))
                    break
    return {"mode": "context", "root": str(root), "scanned": scanned,
            "problems": problems, "warnings": warnings}


def check_image(app_root: Path) -> dict[str, Any]:
    """镜像内自检：只查"不该存在"，不扫凭据（构建上下文那步已经扫过）。"""
    problems: list[str] = []
    for name in FORBIDDEN_NAMES:
        p = app_root / name
        if p.exists():
            problems.append("forbidden_file_in_image: %s" % p)
    for d in FORBIDDEN_DIRS:
        p = app_root / d
        if p.exists() and d != ".git":
            problems.append("forbidden_dir_in_image: %s" % p)
    for path in app_root.rglob("*"):
        if path.is_file() and path.name.lower().endswith(FORBIDDEN_SUFFIX):
            problems.append("forbidden_suffix_in_image: %s" % path.relative_to(app_root))
    return {"mode": "image", "root": str(app_root), "problems": problems}


def check_dockerfile(path: Path) -> dict[str, Any]:
    """镜像必须能回答"这是哪一版"：缺 LABEL 的镜像无法追溯。"""
    problems: list[str] = []
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    for label in ("org.opencontainers.image.version", "org.opencontainers.image.revision"):
        if label not in text:
            problems.append("missing_label: %s" % label)
    if "ARG GIT_SHA" not in text and "ARG BUILD_VERSION" not in text:
        problems.append("missing_build_arg: GIT_SHA/BUILD_VERSION")
    return {"mode": "dockerfile", "path": str(path), "problems": problems}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("context", "image", "dockerfile", "all"), default="context")
    ap.add_argument("--root", default=None)
    args = ap.parse_args(argv)
    root = Path(args.root or os.environ.get("FUNDANA_ROOT") or Path(__file__).resolve().parents[2])
    reports = []
    if args.mode in ("context", "all"):
        reports.append(check_context(root))
    if args.mode in ("dockerfile", "all"):
        reports.append(check_dockerfile(root / "deploy" / "docker" / "Dockerfile"))
    if args.mode == "image":
        reports.append(check_image(root))
    problems = [p for r in reports for p in r["problems"]]
    print(json.dumps({"ok": not problems, "reports": reports}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
