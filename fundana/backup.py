"""卷外一致性备份、校验与恢复（F-09）。

三条设计约束，都来自第四阶段的真实事故：

1. **必须用 sqlite 在线备份 API，不能 cp。** 库跑在 WAL 模式，直接复制主文件
   会得到"半页 + 缺 WAL"的副本，恢复时报 malformed；`VACUUM INTO` 又会
   长时间占写锁。backup API 走增量页复制，源库只短暂加读锁。
2. **备份不能和生产卷同生共死。** 之前唯一一份库备份就在 /app/var/db/ 里，
   卷丢了两份一起没。这里默认目标目录由调用方给（宿主 bind mount），并在
   manifest 里记下"是否落在生产卷内"，落在里面直接告警。
3. **备份必须可验证、可恢复，而不只是"文件存在"。** 每个产物都记 size+sha256，
   库副本做 quick_check，reports 与 manifest 的产物数对账；`restore` 在
   隔离目录里真解一遍再校验一次。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tarfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from . import db as db_mod

MANIFEST = "manifest.json"
DB_NAME = "fundana.db"
REPORTS_TAR = "reports.tar.gz"
STATE_TAR = "state.tar.gz"
RAW_TAR = "raw.tar.gz"
PROTECT_MARKER = "PROTECTED"
FAILED_MARKER = "FAILED"
# F-102：在途标记与锁。备份跑 20 分钟，期间目录里有半套产物；没有在途标记时
# 它长得跟"0 字节空目录"和"完整包"都只差一个文件，事后只能靠猜。
IN_FLIGHT = "IN_FLIGHT.json"
INTERRUPTED = "INTERRUPTED"
LOCK_NAME = ".backup.lock"
STALE_INFLIGHT_S = 6 * 3600
# label 前缀命中即自动加保护：迁移前、里程碑必须留在保留策略之外。
PRE_PROTECT_PREFIXES = ("pre-", "milestone")
CONFIG_FILES = ("app.yaml", "source_registry.yaml", "field_policy.yaml")
KEEP_DAILY = 7
KEEP_WEEKLY = 4


# ── 小工具 ──────────────────────────────────────────────────────────────
def _sha256(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def _stamp(now: datetime | None = None) -> str:
    return (now or datetime.now(db_mod.CN)).strftime("%Y%m%dT%H%M%S")


def _inside(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except (ValueError, OSError):
        return False


# ── 备份 ────────────────────────────────────────────────────────────────
def _same_gen(a, b) -> bool:
    """发布代号比较：manifest/validated.json 里可能是 int 也可能是 str。"""
    if not a and not b:            # None / "" / 0 都是"还没有发布"
        return True
    if a is None or b is None:
        return False
    try:
        return int(a) == int(b)
    except (TypeError, ValueError):
        return str(a) == str(b)



def _atomic_json(path: Path, payload: dict) -> None:
    """原子写 JSON：写 .tmp + fsync + os.replace。manifest 半截就是废包。"""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _age_seconds(value) -> float | None:
    ts = db_mod.parse_ts(value)
    if ts is None:
        return None
    now = datetime.now(ts.tzinfo) if ts.tzinfo else datetime.now()
    return (now - ts).total_seconds()


class InFlight:
    """F-102：一个备份包的在途状态（running / phase / heartbeat / artifacts）。

    目录里先有标记再放产物：进程被打断时，目录不会只剩"半套文件 + 无说明"。
    heartbeat 每次 phase 刷新，中断判定靠它，不靠人记得住上次跑到哪。
    """

    def __init__(self, target, name: str):
        self.target = Path(target)
        self.path = self.target / IN_FLIGHT
        self.data = {"name": name, "state": "running", "phase": "start",
                     "pid": os.getpid(), "host": os.environ.get("HOSTNAME", ""),
                     "started_at": db_mod.now_iso(),
                     "heartbeat_at": db_mod.now_iso(),
                     "artifacts": [], "bytes_done": 0}
        _atomic_json(self.path, self.data)

    def phase(self, phase: str, artifacts=None, bytes_done=None) -> None:
        self.data["phase"] = phase
        self.data["heartbeat_at"] = db_mod.now_iso()
        if artifacts is not None:
            self.data["artifacts"] = list(artifacts)
        if bytes_done is not None:
            self.data["bytes_done"] = int(bytes_done)
        _atomic_json(self.path, self.data)

    def complete(self) -> None:
        self.data["state"] = "complete"
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass


def state_of(path) -> str:
    """F-102：恢复点目录的状态机。

    complete / invalid（有 manifest 但 valid=false）/ failed（FAILED 标记）
    / in_flight（心跳新鲜）/ interrupted（心跳过期或已标 INTERRUPTED）
    / partial（有产物无任何标记）/ empty（0 文件）/ missing。
    """
    p = Path(path)
    if not p.is_dir():
        return "missing"
    if (p / MANIFEST).exists():
        try:
            m = json.loads((p / MANIFEST).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return "invalid"
        ok = m.get("valid") is not False and not m.get("failure")
        return "complete" if ok else "invalid"
    if (p / FAILED_MARKER).exists():
        return "failed"
    if (p / INTERRUPTED).exists():
        return "interrupted"
    files = [x for x in p.rglob("*") if x.is_file()]
    if not files:
        return "empty"
    if (p / IN_FLIGHT).exists():
        try:
            info = json.loads((p / IN_FLIGHT).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            info = {}
        age = _age_seconds(info.get("heartbeat_at") or info.get("started_at"))
        if age is not None and age > STALE_INFLIGHT_S:
            return "interrupted"
        return "in_flight"
    return "partial"


def acquire_lock(out_root, *, stale_s: int = STALE_INFLIGHT_S) -> dict:
    """F-102：同一 out_root 同时只允许一个备份进程（跨容器用文件锁）。"""
    out_root = Path(out_root)
    out_root.mkdir(parents=True, exist_ok=True)
    lock = out_root / LOCK_NAME
    payload = {"pid": os.getpid(), "host": os.environ.get("HOSTNAME", ""),
               "started_at": db_mod.now_iso()}
    for attempt in (0, 1):
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                info = json.loads(lock.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                info = {}
            age = _age_seconds(info.get("started_at"))
            if age is None or age < stale_s or attempt:
                return {"acquired": False, "holder": info, "lock": str(lock)}
            lock.unlink(missing_ok=True)
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
        return {"acquired": True, "lock": str(lock), "payload": payload}
    return {"acquired": False, "lock": str(lock)}


def release_lock(out_root) -> None:
    lock = Path(out_root) / LOCK_NAME
    try:
        info = json.loads(lock.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        info = {}
    if int(info.get("pid") or 0) == os.getpid():
        lock.unlink(missing_ok=True)


def sweep(out_root, *, dry_run: bool = False, min_age_s: int = 600) -> dict:
    """F-102：清理没有 manifest 的残留目录，并给"有产物没标记"的目录补标。

    只做三件事：0 文件目录（且够老）直接删并用返回值记账；有产物但没有任何
    标记的写 INTERRUPTED.json；在途/中断目录一律保留现场，等人工判断。
    有 manifest 的目录（含 valid=false）不碰——那是失败现场，prune 才有权处置。
    """
    out_root = Path(out_root)
    res = {"scanned": 0, "cleaned": [], "marked": [], "skipped": []}
    if not out_root.is_dir():
        return res
    for child in sorted(out_root.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        res["scanned"] += 1
        st = state_of(child)
        if st in ("complete", "invalid", "failed"):
            res["skipped"].append({"path": str(child), "state": st})
            continue
        files = [x for x in child.rglob("*") if x.is_file()]
        size = sum(x.stat().st_size for x in files)
        age = _age_seconds(datetime.fromtimestamp(child.stat().st_mtime).isoformat())
        if age is not None and age < min_age_s:
            res["skipped"].append({"path": str(child), "state": st,
                                    "reason": "too_young"})
            continue
        if not files or size == 0:
            rec = {"path": str(child), "state": st, "bytes": size}
            if not dry_run:
                shutil.rmtree(child, ignore_errors=True)
            res["cleaned"].append(rec)
            continue
        payload = {"state": st, "detected_at": db_mod.now_iso(),
                   "files": len(files), "bytes": size,
                   "reason": ("no_manifest_no_inflight" if st == "partial"
                              else "stale_in_flight")}
        if not dry_run:
            _atomic_json(child / INTERRUPTED, payload)
        res["marked"].append({"path": str(child), "state": st, "bytes": size})
    return res

def _reports_facts(report_root) -> dict[str, Any]:
    """reports 侧的发布点：指针指向哪个 revision、那一代的 generation/publication_id。

    三个来源，逐个读、读不到就留 None：
      * `.publication_current` —— 线上真正在服务的 revision（symlink 或纯文本路径）
      * revision 里的 `validated.json` —— publication_id / run_id
      * `publication_state.json` —— generation（validated.json 里没有这个字段）

    不做任何推断：读不到就报"不可核对"，绝不猜成一致。
    """
    root = Path(report_root)
    facts: dict[str, Any] = {"root": str(root), "pointer": None, "revision": None,
                             "generation": None, "publication_id": None, "run_id": None,
                             "generation_source": None, "pointer_matches_state": None,
                             "note": None}
    if not root.is_dir():
        facts["note"] = "reports 目录不存在"
        return facts
    ptr = root / ".publication_current"
    rel = ""
    try:
        if ptr.is_symlink():
            rel = (os.readlink(str(ptr)) or "").strip()
            facts["pointer"] = rel
        elif ptr.is_file():
            rel = ptr.read_text(encoding="utf-8").strip()
            facts["pointer"] = rel
        else:
            facts["note"] = "无 .publication_current"
    except OSError as exc:
        facts["note"] = "指针不可读: %s" % exc
    # 指针缺失/为空时**不再提前返回**：publication_state.json 里的 generation 仍
    # 是判断"库与产物是否同一代"的关键，读不到才是真的不可核对。
    if rel:
        facts["revision"] = rel
        vj = root / rel / "validated.json"
        if vj.is_file():
            try:
                data = json.loads(vj.read_text(encoding="utf-8"))
                facts["publication_id"] = data.get("publication_id")
                facts["run_id"] = data.get("run_id")
                if data.get("generation") is not None:
                    facts["generation"] = data.get("generation")
                    facts["generation_source"] = "validated.json"
            except (OSError, ValueError) as exc:
                facts["note"] = "validated.json 不可解析: %s" % exc
        else:
            facts["note"] = "revision 里没有 validated.json: %s" % rel
    state_path = root / "publication_state.json"
    if state_path.is_file():
        try:
            st = json.loads(state_path.read_text(encoding="utf-8"))
            if st.get("generation") is not None:
                facts["generation"] = st.get("generation")
                facts["generation_source"] = "publication_state.json"
            facts["publication_id"] = facts["publication_id"] or st.get("publication_id")
            facts["run_id"] = facts["run_id"] or st.get("run_id")
            srev = (st.get("revision_path") or "").rstrip("/")
            if srev:
                facts["pointer_matches_state"] = (srev == rel.rstrip("/")
                                                  or srev.split("/")[-1] == rel.rstrip("/").split("/")[-1])
        except (OSError, ValueError) as exc:
            facts.setdefault("note", None)
            facts["state_note"] = "publication_state.json 不可解析: %s" % exc
    return facts


def create(cfg, out_root, *, keep_daily: int = KEEP_DAILY, keep_weekly: int = KEEP_WEEKLY,
           include_raw: bool = False, include_reports: bool = True,
           include_state: bool = True,
           label: str | None = None, now: datetime | None = None,
           prune: bool = True) -> dict[str, Any]:
    """打一份一致性备份（F-102：同一 out_root 加互斥锁，包内落在途标记）。"""
    out_root = Path(out_root)
    lock = acquire_lock(out_root)
    if not lock.get("acquired"):
        raise RuntimeError("backup_already_running: %s（持有者 %r）"
                           % (lock.get("lock"), lock.get("holder")))
    try:
        return _create_impl(cfg, out_root, keep_daily=keep_daily,
                            keep_weekly=keep_weekly, include_raw=include_raw,
                            include_reports=include_reports,
                            include_state=include_state, label=label, now=now,
                            prune=prune)
    finally:
        release_lock(out_root)


def _create_impl(cfg, out_root, *, keep_daily: int = KEEP_DAILY, keep_weekly: int = KEEP_WEEKLY,
           include_raw: bool = False, include_reports: bool = True,
           include_state: bool = True,
           label: str | None = None, now: datetime | None = None,
           prune: bool = True) -> dict[str, Any]:
    """打一份一致性备份到 out_root/<stamp>/，返回 manifest。

    include_raw 默认 False：raw 目录是缓存，可重取，且体积远大于库；需要
    "证据级"备份时显式打开。

    include_state 默认 True：freeze/（阈值冻结）与 state/（调度器心跳、发布状态）
    体积小、恢复后要靠它解释"这一轮用的什么阈值线、调度器认为上次跑到哪"，
    缺了就只能靠猜。
    """
    started = time.time()
    out_root = Path(out_root)
    out_root.mkdir(parents=True, exist_ok=True)
    name = _stamp(now) + (("-" + label) if label else "")
    target = out_root / name
    if target.exists():
        raise FileExistsError("备份目录已存在: %s" % target)
    target.mkdir(parents=True)
    # F-102：先落在途标记再放产物；phase 每推进一步刷一次心跳。
    flight = InFlight(target, name)
    flight.phase("db")

    artifacts: list[dict[str, Any]] = []

    # 0) 一致性边界（F-40）：sqlite 在线备份全程持读事务，副本等于**开始复制那一刻**
    #    的库；reports 是文件，会在备份期间被发布改写。所以在复制前后各读一次
    #    reports 发布点：两次相同 ⇒ 期间没发生发布；且必须等于快照的 generation。
    #    否则恢复出来是"库旧产物新"的错配体（raw63 就是这样：库 94 / reports 95）。
    reports_on = bool(include_reports and Path(cfg.report_root).is_dir())
    rfacts_before = _reports_facts(cfg.report_root) if reports_on else None

    # 1) 库：在线备份 API（WAL 安全，不阻塞采集）
    dst_path = target / DB_NAME
    check = _copy_db(cfg.db_path, dst_path)
    artifacts.append({"name": DB_NAME, "bytes": dst_path.stat().st_size,
                      "sha256": _sha256(dst_path), "quick_check": check})
    flight.phase("reports" if reports_on else "config", artifacts)

    # 2) reports：产物 + 指针 + 发布状态一起进 tar，避免"库对了、产物没了"
    rfacts: dict[str, Any] | None = None
    refiles = -1
    if reports_on:
        # reports 根可能是符号链接（隔离演练、把大盘挪到别的卷）。tarfile 不跟随
        # 根符号链接：会把"链接本身"打进包（243 字节），恢复时再抛
        # AbsoluteLinkError，而 manifest 仍标 valid —— 一个既不能恢复又看起来
        # 正常的假恢复点。这里先解引用，并统计真实文件数。
        reports_src = Path(cfg.report_root)
        if reports_src.is_symlink():
            reports_src = reports_src.resolve()
        refiles = sum(1 for p in reports_src.rglob("*") if p.is_file())
        tar_path = target / REPORTS_TAR
        with tarfile.open(tar_path, "w:gz", compresslevel=3) as tf:
            tf.add(str(reports_src), arcname="reports")
        artifacts.append({"name": REPORTS_TAR, "bytes": tar_path.stat().st_size,
                          "sha256": _sha256(tar_path)})
        # 记下 reports 侧的发布点，用来和库的 generation 交叉核对：两份产物来自
        # 不同时点时（库 93、reports 94），恢复出来是"库旧产物新"的错配体。
        rfacts = _reports_facts(cfg.report_root)

    # 3) 配置：没有它，恢复出来的库跑在什么阈值下无从得知
    cfg_dir = target / "config"
    cfg_dir.mkdir()
    for fn in CONFIG_FILES:
        srcf = Path(cfg.root) / "config" / fn
        if srcf.is_file():
            shutil.copy2(srcf, cfg_dir / fn)
            artifacts.append({"name": "config/" + fn,
                              "bytes": (cfg_dir / fn).stat().st_size,
                              "sha256": _sha256(cfg_dir / fn)})

    # 3b) freeze/state（可选，默认开）：阈值冻结与调度器状态
    if include_state:
        parts = [Path(cfg.freeze_dir), Path(cfg.root) / "var" / "state"]
        existing = [p for p in parts if p.is_dir()]
        if existing:
            state_tar = target / STATE_TAR
            with tarfile.open(state_tar, "w:gz", compresslevel=1) as tf:
                for p in existing:
                    tf.add(str(p), arcname="var/" + p.name)
            artifacts.append({"name": STATE_TAR, "bytes": state_tar.stat().st_size,
                              "sha256": _sha256(state_tar)})

    flight.phase("state", artifacts)
    # 4) raw（可选）
    if include_raw and Path(cfg.raw_dir).is_dir():
        raw_tar = target / "raw.tar.gz"
        with tarfile.open(raw_tar, "w:gz", compresslevel=1) as tf:
            tf.add(str(cfg.raw_dir), arcname="raw")
        artifacts.append({"name": "raw.tar.gz", "bytes": raw_tar.stat().st_size,
                          "sha256": _sha256(raw_tar)})

    flight.phase("raw" if any(a["name"] == RAW_TAR for a in artifacts) else "facts",
                 artifacts)
    # 5) 版本与数据点：恢复后要能回答"这是哪一版、数据到哪天"
    #    必须读**备份副本**，不能读活库：备份要跑 20 分钟，期间活库可能被迁移或
    #    刚写完新一轮，读活库会写出一份"manifest 说 0050、副本里是 0043"的错账。
    snap = _db_facts(dst_path)
    snap["quick_check"] = check
    consistency: dict[str, Any] = {}
    valid = check == "ok"
    if rfacts is not None:
        unchanged = _same_gen(rfacts_before.get("generation"), rfacts.get("generation"))
        matches = _same_gen(rfacts.get("generation"), snap.get("generation"))
        rfacts["db_generation"] = snap.get("generation")
        rfacts["generation_before_copy"] = rfacts_before.get("generation")
        rfacts["unchanged_during_backup"] = bool(unchanged)
        rfacts["consistent_with_db"] = bool(matches)
        rfacts["file_count"] = refiles
        consistency = {"publication_during_backup": not unchanged,
                       "reports_vs_db": bool(matches),
                       "reports_empty": refiles <= 0}
        # reports 空包（0 个文件）不算一致性通过：恢复出来只剩一个库，
        # 指针/state/归档全没了，却会被 is_valid() 当恢复点。
        valid = valid and unchanged and matches and refiles > 0
    manifest = {
        "created_at": db_mod.now_iso(),
        "elapsed_s": round(time.time() - started, 1),
        "app": {"code_version": cfg.code_version, "config_hash": cfg.config_hash,
                "image": os.environ.get("FUNDANA_IMAGE", ""),
                "image_id": os.environ.get("FUNDANA_IMAGE_ID", ""),
                "container": os.environ.get("HOSTNAME", "")},
        "paths": {"db": str(cfg.db_path), "reports": str(cfg.report_root),
                  "raw": str(cfg.raw_dir), "out": str(target),
                  "out_inside_production_volume": _inside(target, Path(cfg.root) / "var")},
        "db": snap,
        "reports": rfacts,
        "consistency": consistency,
        "valid": bool(valid),
        "artifacts": artifacts,
        "total_bytes": sum(a["bytes"] for a in artifacts),
        "retention": {"keep_daily": keep_daily, "keep_weekly": keep_weekly},
    }
    if not valid:
        # 失败现场保留，但显式标记：不能被 latest() 选中、不能被 prune 删掉、
        # 不能被 restore 当成可用恢复点。改 manifest 里的字段"洗白"会被 verify 抓住。
        manifest["failure"] = {
            "kind": "inconsistent",
            "db_quick_check": check,
            "reports": (rfacts or {}).get("note"),
            "detail": consistency,
        }
        (target / FAILED_MARKER).write_text(
            json.dumps(manifest["failure"], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
    # 含 raw / 受保护这两件事必须落到 manifest 里：恢复前置守卫（guards）读的是
    # 磁盘上的 manifest，只在内存里改一个字段等于没写——0064 首次迁移就被这一点
    # 卡住过一次（包里有 raw.tar.gz、目录里有 PROTECTED，manifest 却是空的）。
    manifest["includes_raw"] = any(a["name"] == RAW_TAR for a in artifacts)
    if label and label.startswith(PRE_PROTECT_PREFIXES):
        # 迁移前/里程碑备份独立保护：prune 永远跳过带标记的目录。
        protect(target)
        manifest["protected"] = True

    if prune:
        manifest["pruned"] = prune_old(out_root, keep_daily=keep_daily,
                                       keep_weekly=keep_weekly, keep=name)
    # F-102：manifest 原子落地，然后才撤在途标记。反过来的话，崩溃会留下
    # "无 manifest 但有产物"的目录，只能靠 sweep 事后补标。
    _atomic_json(target / MANIFEST, manifest)
    flight.phase("complete", artifacts, manifest.get("total_bytes"))
    flight.complete()
    return manifest


def _copy_db(src_path, dst_path) -> str:
    """把活库在线复制成备份副本，返回副本的 quick_check 结果。

    先按读写打开（WAL 需要 shm/wal 的写权限）；卷被挂成 `:ro` 时退回只读 URI。
    两条路都失败才抛错——不要静默产出一份不可用的副本。
    """
    last: Exception | None = None
    for mode in ("rw", "ro"):
        try:
            if mode == "rw":
                src = sqlite3.connect(str(src_path), timeout=30)
            else:
                uri = "file:%s?mode=ro" % str(src_path).replace("\\", "/")
                src = sqlite3.connect(uri, uri=True, timeout=30)
            try:
                dst = sqlite3.connect(str(dst_path))
                try:
                    src.backup(dst)
                    dst.execute("PRAGMA journal_mode=DELETE")   # 备份里不留 WAL 尾巴
                    return dst.execute("PRAGMA quick_check").fetchone()[0]
                finally:
                    dst.close()
            finally:
                src.close()
        except sqlite3.Error as exc:
            last = exc
            try:
                Path(dst_path).unlink()
            except OSError:
                pass
    raise last if last else RuntimeError("备份失败")


def _db_facts(db_path) -> dict[str, Any]:
    """备份副本的数据事实：迁移版本、发布代号、净值日、各表规模。

    只读备份出来的 db 文件，绝不读活库——否则备份期间发生迁移/新发布，
    manifest 描述的就是另一份数据。
    """
    facts: dict[str, Any] = {}
    try:
        # 直接连库：备份常常在迁移/部署前跑，此时 db.connect 的 WAL/PRAGMA 设置
        # 可能因只读挂载或旧 schema 失败，不该让"取事实"拖垮整份备份。
        conn = sqlite3.connect(str(db_path), timeout=10)
        conn.row_factory = sqlite3.Row
    except Exception as exc:                            # noqa: BLE001
        return {"error": str(exc)}
    try:
        def one(sql, default=None):
            try:
                row = conn.execute(sql).fetchone()
                return row[0] if row else default
            except Exception:                            # noqa: BLE001
                return default

        facts["schema_version"] = one(
            "SELECT version FROM schema_migration ORDER BY version DESC LIMIT 1")
        facts["generation"] = one("SELECT MAX(generation) FROM publication")
        facts["publication_id"] = one(
            "SELECT publication_id FROM publication ORDER BY generation DESC LIMIT 1")
        facts["publication_status"] = one(
            "SELECT status FROM publication ORDER BY generation DESC LIMIT 1")
        # F-58（Stage 6.9）：nav_as_of 曾直接取 max(nav_date)，于是"备份里的最新净值日"
        # 被当成"已发布净值日"读——12-09 有净值、发布还停在 12-08 时，manifest 会
        # 声称发布了 12-09 的数据。三类日期必须分开写：
        #   published_*   已提交 publication 声称的净值日 / 指标日（对外承诺的口径）
        #   db_latest_*   备份副本里实际存在的最新净值日 / 指标日（数据面事实）
        #   nav_as_of     兼容旧读者：有发布就用 published_nav_as_of，否则退回 db 最新，
        #                 并用 nav_as_of_source 标明来源，不静默混用。
        facts["published_nav_as_of"] = one(
            "SELECT nav_as_of FROM publication WHERE status='committed'"
            " ORDER BY generation DESC LIMIT 1")
        facts["published_metric_as_of"] = one(
            "SELECT metric_as_of FROM publication WHERE status='committed'"
            " ORDER BY generation DESC LIMIT 1")
        facts["db_latest_nav_date"] = one("SELECT MAX(nav_date) FROM fund_nav_daily")
        facts["db_latest_metric_date"] = one("SELECT MAX(as_of) FROM fund_metric_daily")
        facts["nav_as_of"] = (facts["published_nav_as_of"]
                              or facts["db_latest_nav_date"])
        facts["nav_as_of_source"] = ("published" if facts["published_nav_as_of"]
                                     else "db_latest")
        facts["backup_created_at"] = datetime.now().astimezone().isoformat(
            timespec="seconds")
        facts["funds"] = one("SELECT COUNT(*) FROM fund")
        facts["nav_rows"] = one("SELECT COUNT(*) FROM fund_nav_daily")
        facts["latest_run"] = one(
            "SELECT run_id FROM run ORDER BY started_at DESC LIMIT 1")
        facts["latest_run_status"] = one(
            "SELECT status FROM run ORDER BY started_at DESC LIMIT 1")
    finally:
        conn.close()
    return facts


# ── 校验 ────────────────────────────────────────────────────────────────
def verify(path) -> dict[str, Any]:
    """逐文件 sha256 + 库 quick_check + 发布一致性；不做恢复。"""
    path = Path(path)
    mpath = path / MANIFEST
    problems: list[str] = []
    if not mpath.is_file():
        return {"ok": False, "problems": ["manifest.json 缺失"], "path": str(path)}
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    if manifest.get("valid") is False or (path / FAILED_MARKER).exists():
        problems.append("backup_marked_invalid: %s"
                        % json.dumps(manifest.get("failure") or {}, ensure_ascii=False)[:200])
    for art in manifest.get("artifacts", []):
        f = path / art["name"]
        if not f.is_file():
            problems.append("artifact_missing: %s" % art["name"])
            continue
        size = f.stat().st_size
        if art.get("bytes") is not None and size != art["bytes"]:
            problems.append("size_mismatch[%s]: manifest=%s actual=%s"
                            % (art["name"], art["bytes"], size))
        sha = _sha256(f)
        if art.get("sha256") and sha != art["sha256"]:
            problems.append("sha256_mismatch[%s]: manifest=%s actual=%s"
                            % (art["name"], art["sha256"][:12], sha[:12]))
    db_file = path / DB_NAME
    if db_file.is_file():
        conn = sqlite3.connect(str(db_file))
        try:
            check = conn.execute("PRAGMA quick_check").fetchone()[0]
            if check != "ok":
                problems.append("db_quick_check: %s" % check)
            gen = conn.execute("SELECT MAX(generation) FROM publication").fetchone()[0]
            if manifest.get("db", {}).get("generation") != gen:
                problems.append("db_generation_mismatch: manifest=%s actual=%s"
                                % (manifest["db"].get("generation"), gen))
            rep = manifest.get("reports") or {}
            if rep.get("generation") is not None:
                if not _same_gen(rep.get("generation"), gen):
                    problems.append("reports_db_generation_mismatch: reports=%s db=%s"
                                    % (rep.get("generation"), gen))
                elif rep.get("consistent_with_db") is False:
                    problems.append("reports_inconsistent_at_backup: reports=%s db=%s"
                                    % (rep.get("generation"), rep.get("db_generation")))
            rc = rep.get("file_count")
            if rc is not None and int(rc) <= 0:
                problems.append("reports_archive_empty: file_count=%s" % rc)
        except Exception as exc:                         # noqa: BLE001
            problems.append("db_unreadable: %s" % exc)
        finally:
            conn.close()
    if manifest.get("paths", {}).get("out_inside_production_volume"):
        problems.append("backup_inside_production_volume: 备份落在生产卷内，卷丢即全丢")
    return {"ok": not problems, "path": str(path), "problems": problems,
            "db": manifest.get("db"), "total_bytes": manifest.get("total_bytes"),
            "created_at": manifest.get("created_at")}


# ── 恢复 ────────────────────────────────────────────────────────────────
def restore(path, target_dir, *, overwrite: bool = False) -> dict[str, Any]:
    """把备份解到隔离目录并复验；返回耗时与恢复点数据日期。

    不碰生产：调用方给 target_dir（隔离卷/临时目录），这里只做解包 + 校验。
    """
    t0 = time.time()
    path = Path(path)
    target_dir = Path(target_dir)
    v = verify(path)
    if not v["ok"]:
        return {"ok": False, "problems": v["problems"], "stage": "verify"}
    manifest = json.loads((path / MANIFEST).read_text(encoding="utf-8"))
    var_dir = target_dir / "var"
    db_dir = var_dir / "db"
    db_dir.mkdir(parents=True, exist_ok=True)
    db_target = db_dir / DB_NAME
    if db_target.exists() and not overwrite:
        return {"ok": False, "stage": "target_exists",
                "problems": ["目标已存在: %s" % db_target]}
    shutil.copy2(path / DB_NAME, db_target)
    t_db = time.time() - t0

    reports_dir = target_dir / "reports"
    reports_problems: list[str] = []
    if (path / REPORTS_TAR).is_file():
        try:
            with tarfile.open(path / REPORTS_TAR, "r:gz") as tf:
                try:
                    tf.extractall(target_dir, filter="data")
                except TypeError:                        # Python < 3.12 无 filter 参数
                    tf.extractall(target_dir)
        except (tarfile.TarError, OSError) as exc:
            # 归档里有绝对符号链接/坏成员时 tarfile 会抛，之前直接冒泡成 traceback，
            # 恢复停在"库已复制、产物没解"，看起来像成功了一半。
            reports_problems.append("reports_restore_failed: %s: %s"
                                    % (type(exc).__name__, exc))
        if not reports_problems:
            n = sum(1 for p in reports_dir.rglob("*") if p.is_file()) if reports_dir.is_dir() else 0
            if n == 0:
                reports_problems.append("reports_restore_empty: %s 解出 0 个文件" % REPORTS_TAR)
    t_reports = time.time() - t0 - t_db

    t_state0 = time.time()
    if (path / STATE_TAR).is_file():
        with tarfile.open(path / STATE_TAR, "r:gz") as tf:
            try:
                tf.extractall(target_dir, filter="data")
            except TypeError:                            # Python < 3.12 无 filter 参数
                tf.extractall(target_dir)
    t_state = time.time() - t_state0

    # raw 原始证据：单独一个 tar，之前 restore 完全没解它，导致恢复出来的库
    # 指向一堆不存在的 raw 文件（F-10 的巡检会全报 missing）。这里补上，
    # 并把"备份里有 raw 但一个文件都没解出来"当成真失败。
    t_raw0 = time.time()
    raw_dir = var_dir / "raw"
    raw_files = raw_bytes = 0
    if (path / RAW_TAR).is_file():
        with tarfile.open(path / RAW_TAR, "r:gz") as tf:
            try:
                tf.extractall(var_dir, filter="data")
            except TypeError:                            # Python < 3.12 无 filter 参数
                tf.extractall(var_dir)
    if raw_dir.is_dir():
        for d, _dirs, fs in os.walk(raw_dir):
            for f in fs:
                raw_files += 1
                raw_bytes += os.path.getsize(os.path.join(d, f))
    t_raw = time.time() - t_raw0

    # 恢复后自检：库可读、发布代号与备份一致
    conn = sqlite3.connect(str(db_target))
    try:
        check = conn.execute("PRAGMA quick_check").fetchone()[0]
        gen = conn.execute("SELECT MAX(generation) FROM publication").fetchone()[0]
        nav = conn.execute("SELECT MAX(nav_date) FROM fund_nav_daily").fetchone()[0]
    finally:
        conn.close()
    problems = []
    if check != "ok":
        problems.append("db_quick_check: %s" % check)
    if gen != manifest.get("db", {}).get("generation"):
        problems.append("generation_mismatch: backup=%s restored=%s"
                        % (manifest["db"].get("generation"), gen))
    files = sum(1 for p in reports_dir.rglob("*") if p.is_file()) if reports_dir.is_dir() else 0
    rep = manifest.get("reports") or {}
    rgen = rep.get("generation")
    problems.extend(reports_problems)
    if rgen is not None and not _same_gen(rgen, gen):
        problems.append("reports_db_generation_mismatch: reports=%s db=%s" % (rgen, gen))
    rfc = rep.get("file_count")
    if rfc is not None and int(rfc) > 0 and files != int(rfc):
        problems.append("reports_file_count_mismatch: manifest=%s restored=%s"
                        % (rfc, files))
    arts = {a["name"]: a for a in (manifest.get("artifacts") or [])}
    if RAW_TAR in arts and raw_files == 0:
        problems.append("raw_tar_empty_after_restore: 备份含 %s 但解出 0 个文件" % RAW_TAR)
    return {"ok": not problems, "problems": problems, "target": str(target_dir),
            "restore_s": round(time.time() - t0, 1),
            "db_copy_s": round(t_db, 1), "reports_extract_s": round(t_reports, 1),
            "state_extract_s": round(t_state, 1), "raw_extract_s": round(t_raw, 1),
            "recovery_point": {"generation": gen, "nav_as_of": nav,
                               "schema_version": manifest.get("db", {}).get("schema_version"),
                               "reports_generation": rgen,
                               "reports_consistent": _same_gen(rgen, gen) if rgen is not None else None},
            "report_files": files, "raw_files": raw_files, "raw_bytes": raw_bytes,
            "startable": not problems}


# ── 保留策略 ────────────────────────────────────────────────────────────
def is_valid(path) -> bool:
    """备份目录是不是一个可用恢复点。

    判据只有 manifest.valid（create 时按一致性边界算出来的），不重新解释数字；
    老版本 manifest 没有这个字段，按"未标记即有效"处理，交给 verify() 的逐文件
    校验兜底。带 FAILED 标记的目录永远算无效。
    """
    path = Path(path)
    if (path / FAILED_MARKER).exists():
        return False
    try:
        manifest = json.loads((path / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return manifest.get("valid") is not False


def protect(path) -> Path:
    """写保护标记：迁移前/重大变更前的关键备份不参与日常清理。

    只写一个 PROTECTED 文件，不动数据——恢复时仍然逐文件校验 sha256。
    """
    path = Path(path)
    if not path.is_dir():
        raise FileNotFoundError("备份目录不存在: %s" % path)
    (path / PROTECT_MARKER).write_text(
        "protected_at=%s\n" % db_mod.now_iso(), encoding="utf-8")
    # manifest 也同步一份：守卫/运维读 manifest 时不至于看到 protected 为空。
    mpath = path / MANIFEST
    if mpath.is_file():
        try:
            manifest = json.loads(mpath.read_text(encoding="utf-8"))
            manifest["protected"] = True
            mpath.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")
        except (OSError, ValueError):
            pass
    return path


def is_protected(path) -> bool:
    return (Path(path) / PROTECT_MARKER).is_file()


def prune_old(out_root, *, keep_daily: int = KEEP_DAILY, keep_weekly: int = KEEP_WEEKLY,
              keep: str | None = None) -> list[str]:
    """保留最近 keep_daily 份 + 每周最后一份（共 keep_weekly 周）；返回删除清单。

    同一天打多份（部署前 + 迁移前）只算一份"当日"，其余按日次保留。
    带 PROTECTED 标记的目录永不删除，也不占用 kept 名额。
    """
    out_root = Path(out_root)
    all_dirs = [p for p in out_root.iterdir()
                if p.is_dir() and (p / MANIFEST).is_file()]
    # 失败现场永不自动删除：它可能是唯一能解释"为什么这一份不能用"的证据。
    entries = sorted([p for p in all_dirs if is_valid(p)],
                     key=lambda p: p.name, reverse=True)
    keep_names: set[str] = set()
    protected = [p for p in entries if is_protected(p)]
    entries = [p for p in entries if not is_protected(p)]
    for p in protected:
        keep_names.add(p.name)
    if keep:
        keep_names.add(keep)
    for p in entries[:max(0, keep_daily)]:
        keep_names.add(p.name)
    seen_weeks: set[str] = set()
    for p in entries:
        stamp = p.name.split("-")[0]
        try:
            week = datetime.strptime(stamp[:8], "%Y%m%d").isocalendar()[:2]
        except ValueError:
            continue
        if week in seen_weeks:
            continue
        seen_weeks.add(week)
        if len(seen_weeks) <= keep_weekly:
            keep_names.add(p.name)
    removed = []
    for p in entries:
        if p.name in keep_names:
            continue
        shutil.rmtree(p, ignore_errors=True)
        removed.append(p.name)
    return removed


def latest(out_root) -> Path | None:
    out_root = Path(out_root)
    if not out_root.is_dir():
        return None
    cands = sorted([p for p in out_root.iterdir()
                    if p.is_dir() and (p / MANIFEST).is_file() and is_valid(p)],
                   key=lambda p: p.name)
    return cands[-1] if cands else None
