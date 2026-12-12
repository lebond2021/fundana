#!/usr/bin/env python3
"""Fund-ANA 容器内调度器：到点跑一次 daily，进程永不退出。

为什么不是 cron / systemd timer / Windows 计划任务：容器里没有 init，宿主也不该被牵扯进来。
这个进程自己就是 scheduler —— `docker compose up -d` 之后它跟 api 一起常驻，
`restart: unless-stopped` 兜住崩溃和重启，宿主只需要 Docker 在跑。

行为
----
* 按 `FUNDANA_DAILY_AT`（默认 `07:30,22:50`，容器本地时区；compose 里 TZ=Asia/Shanghai）
  的每个时刻跑一次 `python -m fundana daily --quiet`，输出直连容器 stdout
  （`docker compose logs scheduler`）。双窗口的意义：07:30 盘前只能用昨日净值，
  22:50 能吃到当天已披露的净值（21:30 时主源批量文件常常还没更新，见 F-95）；晚间没有新净值时 daily 自己 controlled_skip；
* 启动时若某个窗口已过、还在 `FUNDANA_CATCHUP_HOURS`（默认 12）小时内、且该窗口
  之后没跑过，立刻补跑一次（机器关机/容器停了一上午也不会整天没数据）；
* 每 30 秒刷新心跳文件，`--check` 读它当 docker healthcheck（四判据：心跳新鲜、
  next_run 没停在过去、最近一轮没超过 2 天、最近一轮 exit=0）；
* 睡眠用「短睡 + 重算墙钟」，宿主休眠、改时区、改点都不需要重启容器；
* 单次 daily 有 `FUNDANA_DAILY_TIMEOUT`（默认 7200 秒）超时，卡死不会拖到第二天。

用法
----
    python deploy/docker/scheduler.py            # 常驻（容器 entrypoint）
    python deploy/docker/scheduler.py --once     # 立刻跑一次然后退出（手工补跑/演练）
    python deploy/docker/scheduler.py --check    # 心跳检查，0=健康 1=过期
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import threading
import time
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path

DEFAULT_AT = "07:30,22:50"
POLL_SECONDS = 30
ROOT = Path(os.environ.get("FUNDANA_ROOT", "/app"))
HEARTBEAT = Path(os.environ.get("FUNDANA_HEARTBEAT", str(ROOT / "var" / "state" / "scheduler-heartbeat.json")))
CATCHUP_HOURS = float(os.environ.get("FUNDANA_CATCHUP_HOURS", "12"))
MAX_RUN_SECONDS = int(os.environ.get("FUNDANA_DAILY_TIMEOUT", "7200"))
HEARTBEAT_MAX_AGE = int(os.environ.get("FUNDANA_HEARTBEAT_MAX_AGE", "900"))
# 两轮日更之间的最大允许间隔：双窗口下正常不超过 ~14 小时，给到 2 天算真异常。
STALE_RUN_SECONDS = float(os.environ.get("FUNDANA_STALE_RUN_SECONDS", str(2 * 86400)))

_stop = False


def _health_mod():
    """fundana.health 的分层判据（F-96）。导入失败时返回 None，调用方退回旧判据。"""
    try:
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from fundana import health as health_mod
        return health_mod
    except Exception:                             # noqa: BLE001 - 心跳不能因导入崩
        return None


def classify_outcome(status: object, reason: object = None,
                     blocked_by: object = None) -> dict:
    """把一轮 daily 的返回分成 成功/受控跳过/并发占用/技术异常。"""
    mod = _health_mod()
    if mod is not None:
        return mod.classify(status, reason=reason, blocked_by=blocked_by)
    text = str(status or "").lower()
    outcome = ("success" if text in ("ok", "success", "done")
               else "controlled_skip" if text in ("skipped", "controlled_skip")
               else "failed")
    return {"outcome": outcome, "status": text or None, "reason": reason,
            "blocked_by": list(blocked_by or []), "label": outcome}


def log(message: str) -> None:
    print("[%s] %s" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), message), flush=True)


def parse_slots(raw: str) -> list[dtime]:
    """把 "07:30,21:30" 解析成升序去重的 dtime 列表；写错就让容器起不来，比静默错点强。"""
    text = (DEFAULT_AT if raw is None else str(raw)).strip()
    slots: list[dtime] = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        pieces = part.split(":")
        if len(pieces) != 2:
            raise SystemExit("FUNDANA_DAILY_AT 要 HH:MM[,HH:MM]，收到 %r" % raw)
        try:
            hour, minute = int(pieces[0]), int(pieces[1])
        except ValueError:
            raise SystemExit("FUNDANA_DAILY_AT 要 HH:MM[,HH:MM]，收到 %r" % raw)
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise SystemExit("FUNDANA_DAILY_AT 越界：%r" % part)
        slots.append(dtime(hour=hour, minute=minute))
    if not slots:
        raise SystemExit("FUNDANA_DAILY_AT 为空：%r" % raw)
    return sorted(set(slots))


def target_on(day: date, at: dtime) -> datetime:
    return datetime.combine(day, at)


def next_target(now: datetime, slots: list[dtime]) -> datetime:
    candidates = []
    for at in slots:
        today = target_on(now.date(), at)
        candidates.append(today if today > now else target_on(now.date() + timedelta(days=1), at))
    return min(candidates)


def read_heartbeat() -> dict:
    try:
        data = json.loads(HEARTBEAT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_heartbeat(**fields: object) -> None:
    payload = {
        "pid": os.getpid(),
        "updated_at": time.time(),
        "updated_at_local": datetime.now().isoformat(timespec="seconds"),
    }
    payload.update(fields)
    HEARTBEAT.parent.mkdir(parents=True, exist_ok=True)
    tmp = HEARTBEAT.with_suffix(HEARTBEAT.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, HEARTBEAT)


def beat_payload(prev: dict, *, slots: list[str], next_run: str,
                 last_run_at: float | None, last_exit: int | None,
                 extra: dict | None = None) -> dict:
    """心跳合并：跑完 daily 才写的字段必须跨轮保留。

    旧实现每次轮询都只写基础字段，30 秒后就把 last_duration_s / last_slot
    覆盖成缺省值，页面永远看不到上一轮耗时（线上 2026-12-04 的心跳就是这样）。
    """
    payload: dict = {
        "slots": slots,
        "next_run": next_run,
        "last_run_at": last_run_at,
        "last_exit": last_exit,
        "last_run_at_local": (datetime.fromtimestamp(last_run_at).isoformat(timespec="seconds")
                              if isinstance(last_run_at, (int, float)) else None),
    }
    # F-96：一轮 daily 的分层结论必须跨轮保留，否则 30 秒后的轮询会把
    # "受控跳过"覆盖成缺省值，healthcheck 又回去只看 last_exit。
    for key in ("last_duration_s", "last_slot", "last_outcome", "last_status",
                "last_reason", "last_blocked_by", "last_outcome_label"):
        if prev.get(key) is not None:
            payload[key] = prev[key]
    payload.update(extra or {})
    return payload


DB_PATH = Path(os.environ.get("FUNDANA_DB", str(ROOT / "var" / "db" / "fundana.db")))

# F-09：备份目标必须是宿主 bind mount（卷外）。空值 = 不备份，并在心跳里显式记
# "未配置"，避免"以为有备份、其实没有"。
BACKUP_DIR = os.environ.get("FUNDANA_BACKUP_DIR", "").strip()
BACKUP_TIMEOUT = int(os.environ.get("FUNDANA_BACKUP_TIMEOUT", "3600"))
BACKUP_MIN_INTERVAL = float(os.environ.get("FUNDANA_BACKUP_MIN_INTERVAL_HOURS", "20")) * 3600
# 超过 30 小时没有新备份就算异常：日更两次/天，正常不会拖这么久。
BACKUP_STALE_SECONDS = float(os.environ.get("FUNDANA_BACKUP_STALE_HOURS", "30")) * 3600
# §七.5：首次启动的宽限。真规模备份要 20 分钟以上，不能因为"刚起来还没备完"
# 就把容器判成不健康——那会与 depends_on: service_healthy 形成启动死锁。
BACKUP_STARTUP_GRACE = float(os.environ.get("FUNDANA_BACKUP_STARTUP_GRACE_HOURS", "1")) * 3600
STARTED_AT = time.time()


def backup_due(last_backup_at: float | None) -> bool:
    """§七.5：周期备份判据（与 daily 成败解耦）。"""
    if not BACKUP_DIR:
        return False
    if last_backup_at is None:
        return True
    return (time.time() - float(last_backup_at)) > BACKUP_MIN_INTERVAL


def run_backup(label: str = "daily") -> tuple[int, float]:
    """跑一次卷外备份；未配置目录时返回 (-1, 0) 表示跳过。"""
    if not BACKUP_DIR:
        return -1, 0.0
    started = time.time()
    argv = [sys.executable, "-m", "fundana", "backup", "--out", BACKUP_DIR, "--label", label]
    # §五：日常备份默认连 raw 一起打（证据级）。raw 只是缓存、体积大，所以给了
    # FUNDANA_BACKUP_INCLUDE_RAW=0 的逃生口；状态包（freeze/state）由 backup 默认带上。
    if str(os.environ.get("FUNDANA_BACKUP_INCLUDE_RAW", "1")).strip().lower() not in ("0", "false", "no"):
        argv.append("--include-raw")
    log("backup start: %s" % " ".join(argv))
    try:
        proc = subprocess.run(argv, cwd=str(ROOT), capture_output=True, text=True,
                              timeout=BACKUP_TIMEOUT)
        code = proc.returncode
        tail = (proc.stdout or proc.stderr or "").strip().splitlines()[-3:]
        log("backup exit=%s %s" % (code, " | ".join(tail)))
    except subprocess.TimeoutExpired:
        log("backup timeout after %ss" % BACKUP_TIMEOUT)
        code = 124
    return code, time.time() - started


def latest_daily_run_row() -> tuple[str, str] | None:
    """库内最近一轮 daily 的 (status, notes)，只读。用于补齐旧心跳缺失的分层结论。"""
    if not DB_PATH.exists():
        return None
    try:
        import sqlite3
        conn = sqlite3.connect("file:%s?mode=ro" % DB_PATH.as_posix(), uri=True, timeout=5)
        try:
            row = conn.execute(
                "SELECT status, notes FROM run WHERE mode='daily'"
                " ORDER BY started_at DESC LIMIT 1").fetchone()
        finally:
            conn.close()
    except Exception:                             # noqa: BLE001 - 心跳不能因库异常崩
        return None
    if not row:
        return None
    return (str(row[0] or ""), str(row[1] or ""))


def _notes_json(notes: str | None) -> dict:
    body = (notes or "").strip()
    if not body.startswith("{"):
        return {}
    try:
        data = json.loads(body)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _notes_field(notes: str | None, key: str) -> str | None:
    value = _notes_json(notes).get(key)
    return str(value) if value not in (None, "") else None


def _notes_list(notes: str | None, key: str) -> list[str]:
    value = _notes_json(notes).get(key)
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [str(v) for v in value]
    return []


def latest_daily_success_epoch() -> float | None:
    """库里最近一次成功的 daily 完成时刻（epoch 秒），只读。

    调度器只知道自己跑的那一轮：手工 `daily --force` 或一次性容器补跑成功后，
    心跳里的 last_exit 仍是上一轮的 1，健康检查于是长期报「最近一轮 daily exit=1」，
    `/api/v1/health/daily` 却说发布正常——两个仪表盘互相矛盾。
    这里以库为准：只要成功轮发生在最后一次调度运行之后，就把失败标记清掉。
    """
    if not DB_PATH.exists():
        return None
    try:
        import sqlite3
        conn = sqlite3.connect("file:%s?mode=ro" % DB_PATH.as_posix(), uri=True, timeout=5)
        try:
            row = conn.execute(
                "SELECT finished_at FROM run WHERE mode='daily' AND status='success'"
                " ORDER BY finished_at DESC LIMIT 1").fetchone()
        finally:
            conn.close()
    except Exception:                             # noqa: BLE001 - 心跳不能因库异常崩
        return None
    if not row or not row[0]:
        return None
    try:
        return datetime.fromisoformat(str(row[0])).timestamp()
    except ValueError:
        return None


def effective_last_exit(last_run_at: float | None, last_exit: int | None) -> int | None:
    """成功轮晚于最后一次调度运行 → 覆盖失败标记。"""
    if last_exit in (None, 0):
        return last_exit
    ok_at = latest_daily_success_epoch()
    if ok_at is None:
        return last_exit
    if last_run_at is not None and ok_at < last_run_at:
        return last_exit
    return 0


def run_with_beat(job, beat_fn, *, interval: float = POLL_SECONDS):
    """跑长任务时保持心跳（D-1）。

    为什么必须这样：主循环是单线程的，`subprocess.run` 一阻塞，心跳就停在
    "上一轮循环末尾"那一刻。真规模 daily 5～8 分钟、卷外备份 20 分钟以上，
    两段加起来超过 900 秒的 `ops.heartbeat_max_age_s`，于是每次日更+备份
    都会让 `/api/v1/health/daily` 与容器 healthcheck 同时判死——监控上分不清
    "正在备份"和"调度器真的挂了"。

    这里在子进程运行期间起一个守护线程，每 `interval` 秒调一次 `beat_fn`；
    任务结束（含异常）立刻停线程并 join，不留下悬挂写入。
    """
    stop = threading.Event()

    def loop() -> None:
        while not stop.wait(interval):
            try:
                beat_fn()
            except Exception as exc:              # noqa: BLE001 - 心跳失败不能杀掉任务
                log("heartbeat during job failed: %r" % (exc,))

    thread = threading.Thread(target=loop, name="scheduler-beat", daemon=True)
    thread.start()
    try:
        return job()
    finally:
        stop.set()
        thread.join(timeout=max(1.0, interval))


def daily_argv() -> list[str]:
    extra = [part for part in os.environ.get("FUNDANA_DAILY_ARGS", "").split() if part]
    # §七.6：自动调度与人工补跑必须在库里可区分，健康页才说得清"谁跑成的"。
    return [sys.executable, "-m", "fundana", "daily", "--quiet", "--source", "auto", *extra]


def parse_daily_output(text: str | None) -> dict:
    """daily --quiet 会把结果 JSON 打到 stdout；取最后一段能解析的对象。"""
    body = (text or "").strip()
    if not body:
        return {}
    start = body.find("{")
    while start >= 0:
        try:
            data = json.loads(body[start:])
        except ValueError:
            start = body.find("{", start + 1)
            continue
        return data if isinstance(data, dict) else {}
    return {}


def run_daily() -> tuple[int, float, dict]:
    argv = daily_argv()
    log("daily start: %s" % " ".join(argv))
    started = time.time()
    payload: dict = {}
    try:
        # 必须收 stdout：status/reason/blocked_by 是"门禁正常拦截"与"程序失败"
        # 的唯一区分依据（F-96）。输出同时写进日志，方便事后复核。
        proc = subprocess.run(argv, cwd=str(ROOT), timeout=MAX_RUN_SECONDS,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding="utf-8", errors="replace")
        code = proc.returncode
        payload = parse_daily_output(proc.stdout)
        if proc.stdout:
            log("daily output tail: %s" % proc.stdout.strip().splitlines()[-1][:300])
    except subprocess.TimeoutExpired:
        log("daily timeout after %ss, 放弃本次" % MAX_RUN_SECONDS)
        code = 124
    except OSError as exc:
        log("daily 起不来: %r" % (exc,))
        code = 127
    elapsed = time.time() - started
    log("daily done: exit=%s status=%s elapsed=%.1fs"
        % (code, payload.get("status"), elapsed))
    return code, elapsed, payload


def due_slot(now: datetime, slots: list[dtime], last_run_at: float | None) -> datetime | None:
    """返回"该跑但还没跑"的最近一个窗口；没有就返回 None。

    逐窗口判断而不是整天判断：07:30 跑成功后 21:30 必须还能触发，否则双窗口白设。
    补跑窗口（CATCHUP_HOURS）防止关机一上午后还去补一个已经没有意义的早窗口。
    """
    due: list[datetime] = []
    for at in slots:
        todays = target_on(now.date(), at)
        if now < todays:
            continue
        if now > todays + timedelta(hours=CATCHUP_HOURS):
            continue
        if last_run_at and datetime.fromtimestamp(last_run_at) >= todays:
            continue
        due.append(todays)
    return min(due) if due else None


def handle_signal(signum: int, _frame: object) -> None:
    global _stop
    _stop = True
    log("收到信号 %s，准备退出" % signum)


def check_health() -> int:
    """四判据：心跳新鲜、next_run 没停在过去、最近一轮不太久、最近一轮成功。"""
    beat = read_heartbeat()
    if not beat:
        print("FAIL heartbeat 不存在：%s" % HEARTBEAT, flush=True)
        return 1
    problems: list[str] = []
    age = time.time() - float(beat.get("updated_at") or 0)
    if age > HEARTBEAT_MAX_AGE:
        problems.append("heartbeat 过期 %.0fs > %ss" % (age, HEARTBEAT_MAX_AGE))

    next_run = beat.get("next_run")
    if next_run:
        try:
            target = datetime.fromisoformat(str(next_run))
            late = (datetime.now() - target).total_seconds()
            if late > HEARTBEAT_MAX_AGE:
                problems.append("next_run 已过期 %.0fs 未推进：%s" % (late, next_run))
        except ValueError:
            problems.append("next_run 无法解析：%r" % (next_run,))
    else:
        problems.append("next_run 缺失")

    last_run = beat.get("last_run_at")
    if not isinstance(last_run, (int, float)):
        problems.append("从未跑过日更（last_run_at 缺失）")
    elif time.time() - float(last_run) > STALE_RUN_SECONDS:
        problems.append("最近一轮日更已是 %.1f 天前"
                        % ((time.time() - float(last_run)) / 86400.0))

    # F-96：只有"技术异常"才判死。受控跳过（门禁拦截/无新有效日/等披露）与
    # 并发占用都是正常业务状态，判死会让容器长期 unhealthy，把真故障淹没。
    # 旧心跳没有分层字段时才退回 exit 判据，并在信息行标 legacy。
    outcome = beat.get("last_outcome")
    last_exit = beat.get("last_exit")
    if outcome == "failed":
        problems.append("最近一轮 daily 技术异常（%s）"
                        % (beat.get("last_reason") or "无原因码"))
    elif outcome is None and last_exit is not None and int(last_exit) != 0:
        problems.append("最近一轮 daily exit=%s（旧心跳无分层结论）" % last_exit)

    # F-09：备份"配置了但没跑成"必须让容器不健康，否则没人会发现备份断了。
    if BACKUP_DIR:
        last_bk = beat.get("last_backup_at")
        started = beat.get("started_at")
        fresh_boot = (isinstance(started, (int, float))
                      and time.time() - float(started) < BACKUP_STARTUP_GRACE)
        if not isinstance(last_bk, (int, float)):
            if not fresh_boot:
                problems.append("已配置备份目录但从未成功备份")
        elif time.time() - float(last_bk) > BACKUP_STALE_SECONDS:
            problems.append("最近一次备份已是 %.1f 天前"
                            % ((time.time() - float(last_bk)) / 86400.0))
        if beat.get("last_backup_exit") not in (None, 0, -1):
            problems.append("最近一次备份 exit=%s" % beat.get("last_backup_exit"))

    if problems:
        print("FAIL " + "；".join(problems), flush=True)
        return 1
    print(
        "ok age=%.0fs next_run=%s last_run=%s last_exit=%s outcome=%s"
        % (age, next_run, beat.get("last_run_at_local"), last_exit,
           beat.get("last_outcome") or "legacy"),
        flush=True,
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fund-ANA 容器内日更调度器")
    parser.add_argument("--once", action="store_true", help="立刻跑一次 daily 后退出")
    parser.add_argument("--check", action="store_true", help="心跳检查（docker healthcheck 用）")
    parser.add_argument("--at", default=os.environ.get("FUNDANA_DAILY_AT", DEFAULT_AT),
                        help="每天几点，可给多个窗口：HH:MM[,HH:MM]")
    args = parser.parse_args(argv)

    if args.check:
        return check_health()

    slots = parse_slots(args.at)

    if args.once:
        code, _ = run_daily()
        return code

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    beat = read_heartbeat()
    last_run_at = beat.get("last_run_at") if isinstance(beat.get("last_run_at"), (int, float)) else None
    last_exit = beat.get("last_exit")
    last_backup_at = beat.get("last_backup_at") if isinstance(beat.get("last_backup_at"), (int, float)) else None
    last_backup_exit = beat.get("last_backup_exit")
    # F-96：重启后心跳里可能只有旧字段（生产 1.0.24 留下的 last_exit=1）。
    # 用库内最近一轮的 status/notes 补出分层结论，避免"历史误记"贯穿整轮心跳。
    run_outcome: dict | None = None
    if beat.get("last_outcome"):
        run_outcome = {"outcome": beat.get("last_outcome"),
                       "status": beat.get("last_status"),
                       "reason": beat.get("last_reason"),
                       "blocked_by": list(beat.get("last_blocked_by") or []),
                       "label": beat.get("last_outcome_label")}
    else:
        row = latest_daily_run_row()
        if row is not None:
            run_outcome = classify_outcome(row[0], _notes_field(row[1], "reason"),
                                           _notes_list(row[1], "blocked_by"))
            log("heartbeat legacy(last_exit=%s) → 库内最近一轮 %s 判为 %s"
                % (last_exit, row[0], run_outcome.get("outcome")))
    slots_text = ",".join(at.strftime("%H:%M") for at in slots)
    log("scheduler up: slots=%s tz=%s catchup=%sh timeout=%ss heartbeat=%s"
        % (slots_text, os.environ.get("TZ", "?"), CATCHUP_HOURS, MAX_RUN_SECONDS, HEARTBEAT))

    def beat(light: bool = False, **extra: object) -> None:
        fields = dict(extra, last_backup_at=last_backup_at,
                      last_backup_exit=last_backup_exit,
                      backup_dir=BACKUP_DIR or None,
                      started_at=STARTED_AT)
        if run_outcome:
            fields.update(last_outcome=run_outcome.get("outcome"),
                          last_status=run_outcome.get("status"),
                          last_reason=run_outcome.get("reason"),
                          last_blocked_by=run_outcome.get("blocked_by"),
                          last_outcome_label=run_outcome.get("label"))
        # light=True 供长任务期间的保活心跳：不查库（daily 正在写库，没必要为心跳
        # 再开一条只读连接），只推进 updated_at / next_run。
        write_heartbeat(**beat_payload(
            read_heartbeat(),
            slots=[at.strftime("%H:%M") for at in slots],
            next_run=next_target(datetime.now(), slots).isoformat(timespec="seconds"),
            last_run_at=last_run_at,
            last_exit=(last_exit if light else effective_last_exit(last_run_at, last_exit)),
            extra=fields,
        ))

    while not _stop:
        now = datetime.now()
        due = due_slot(now, slots, last_run_at)
        if due is not None:
            log("触发 %s 窗口（现在 %s）" % (due.strftime("%H:%M"), now.strftime("%H:%M")))
            code, elapsed, payload = run_with_beat(run_daily, lambda: beat(light=True))
            last_run_at, last_exit = time.time(), code
            run_outcome = classify_outcome(payload.get("status"), payload.get("reason"),
                                          payload.get("blocked_by"))
            log("本轮结论：%s（status=%s reason=%s）"
                % (run_outcome.get("outcome"), payload.get("status"),
                   run_outcome.get("reason")))
            # 日更成功后立刻打一份卷外备份：这是"数据刚变过"的时刻，也是
            # 唯一能保证备份内容与发布点一致的时刻（F-09）。
            if code == 0 and BACKUP_DIR:
                bcode, _ = run_with_beat(lambda: run_backup("daily"), lambda: beat(light=True))
                last_backup_at, last_backup_exit = (time.time() if bcode == 0 else last_backup_at), bcode
            beat(last_duration_s=round(elapsed, 1),
                 last_slot=due.isoformat(timespec="minutes"))
            continue

        # §七.5：备份不能只挂在 daily 成功之后——日更连续失败（数据源坏、门禁拦）
        # 时恰恰最需要一份可回退的备份。这里按最小间隔独立触发一次。
        if backup_due(last_backup_at):
            log("触发周期备份（上次 %s）" % (
                "从未" if last_backup_at is None
                else "%.1f 小时前" % ((time.time() - float(last_backup_at)) / 3600.0)))
            bcode, belapsed = run_with_beat(lambda: run_backup("periodic"), lambda: beat(light=True))
            last_backup_at, last_backup_exit = (time.time() if bcode == 0 else last_backup_at), bcode
            beat(last_backup_duration_s=round(belapsed, 1))
            continue

        target = next_target(now, slots)
        log("next run at %s" % target.isoformat(sep=" ", timespec="seconds"))
        while not _stop and datetime.now() < target:
            beat()
            time.sleep(min(POLL_SECONDS, max(1.0, (target - datetime.now()).total_seconds())))

    log("scheduler stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
