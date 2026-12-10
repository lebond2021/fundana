"""多源自动任务（Stage 6.9 §13.1）：把受控融合挂进日更，默认关闭。

为什么单独一个模块而不是塞进 daily
----------------------------------
三条纪律要能被测试直接钉住，而不是散落在 daily 的 500 行里：

1) **默认关闭**：multi_source.<src>.enabled 缺省 False。没配置就不发一个请求，
   生产行为与挂载前完全一致（这一点决定了这个改动能不能在窗口前上线）。
2) **dry_run 默认开**：第一次打开某个源，只记账不写 canonical；要写库必须显式
   dry_run: false。
3) **错误隔离**：任一源抛异常只记到该源的结果里，日更继续。多源是增益，不是
   日更的前置条件。

预算（§13.1）：TX 每轮 <= 40 只、DJ 每轮 <= 10 只、EID 20~30 只（EID 尚未接入，
见 status()）。预算写死在 DEFAULTS 里，配置只能调小不能调大。
"""
from __future__ import annotations

from typing import Any

from . import navfusion

# 每轮上限（配置可调小，不可调大）
DEFAULTS = {
    "tx_nav": {"enabled": False, "dry_run": True, "limit": 40},
    "dj_nav": {"enabled": False, "dry_run": True, "limit": 10},
}
# EID 只做证据复核，不进自动融合链路（§13.2：不自动覆盖 canonical）
EID_STATUS = {
    "enabled": False,
    "role": "arbiter_only",
    "reason": ("EID 官方披露接口 https 握手失败、仅 http 可用，且不提供披露时刻；"
               "作为争议复核渠道保留，不接入自动融合"),
}

_KEEP = ("source", "as_of", "codes", "inserted", "skipped_existing", "skipped_future",
         "skipped_invalid", "conflicts", "raw_missing", "dry_run")


def _conf(cfg, src: str) -> dict[str, Any]:
    got = cfg.get("multi_source", src, default=None)
    conf = dict(DEFAULTS[src])
    if isinstance(got, dict):
        for k, v in got.items():
            if k in conf:
                conf[k] = v
    # 预算只许调小
    conf["limit"] = max(0, min(int(conf["limit"]), DEFAULTS[src]["limit"]))
    conf["dry_run"] = bool(conf["dry_run"])
    conf["enabled"] = bool(conf["enabled"])
    return conf


def status(cfg) -> dict[str, Any]:
    """当前多源配置的实际生效值（只读）。"""
    out: dict[str, Any] = {"sources": {}, "eid": dict(EID_STATUS)}
    for src in DEFAULTS:
        out["sources"][src] = _conf(cfg, src)
    out["note"] = ("默认关闭；打开后先跑 dry_run，取得 5 个真实交易日合格证据再写 canonical")
    return out


def run(conn, cfg, fetcher, as_of: str, *, only: tuple[str, ...] | None = None) -> dict[str, Any]:
    """按配置跑一轮多源补缺。只填空档；异常按源隔离，不向上抛。"""
    out: dict[str, Any] = {"as_of": as_of, "sources": {}, "ran": []}
    for src in DEFAULTS:
        if only and src not in only:
            continue
        conf = _conf(cfg, src)
        if not conf["enabled"]:
            out["sources"][src] = {"ok": True, "skipped": "disabled"}
            continue
        if conf["limit"] <= 0:
            out["sources"][src] = {"ok": True, "skipped": "limit_zero"}
            continue
        try:
            codes = navfusion.select_missing(conn, cfg, as_of, limit=conf["limit"])
        except Exception as exc:                       # noqa: BLE001 - 选择器失败按源隔离
            out["sources"][src] = {"ok": False, "stage": "select", "error": str(exc)[:300]}
            continue
        if not codes:
            out["sources"][src] = {"ok": True, "codes": 0, "skipped": "no_targets",
                                   "dry_run": conf["dry_run"]}
            out["ran"].append(src)
            continue
        try:
            stats = navfusion.fuse(conn, cfg, fetcher, codes, as_of=as_of, source=src,
                                   dry_run=conf["dry_run"], note="daily_auto")
        except Exception as exc:                       # noqa: BLE001 - 融合失败按源隔离
            out["sources"][src] = {"ok": False, "stage": "fuse", "error": str(exc)[:300],
                                   "codes": len(codes)}
            continue
        out["sources"][src] = {"ok": True, **{k: stats.get(k) for k in _KEEP}}
        out["ran"].append(src)
    out["ok"] = all(v.get("ok") for v in out["sources"].values())
    return out
