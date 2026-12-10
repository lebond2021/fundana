"""Stage 6 数据源契约：所有新供应商的净值观测都必须是这一个形状。

设计要点（对应 m07338 §三.4 与 F-24 教训）：

* 一条观测绑定一次响应：raw_sha256 / upstream_date / observed_at / nav_date 一起写入，
  不允许「只更新数值、保留旧日期」的写法（影子库用整行 REPLACE）。
* nav_date 是**正式净值所属日期**，不是采集日、不是上游自报时间戳。
* date_evidence 记录这条日期是怎么确定的：官方业务日 / 上游业务日字段 /
  第三方业务日字段 / 只有数值相等 / 无法确定。
* is_official 区分「基金公司经证监会披露」与「商业聚合站」。
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime

PARSER_VERSION = "stage6-2"

NAV_KINDS = ("unit_nav", "money_market")
# value_kind 回答「这个数值是什么」，与 is_official（来源是不是官方披露）正交：
#   official_nav      正式净值（收盘后按合同披露，可进 canonical）
#   intraday_estimate 盘中估值（如 EID GSZ），永不得进 canonical
#   unknown           来源未说明，只能当证据参考
VALUE_KINDS = ("official_nav", "intraday_estimate", "unknown")
DATE_EVIDENCE = ("official_business_date", "upstream_business_date",
                 "third_party_business_date", "numeric_match_only", "none")
QUALITY = ("ok", "suspect_date", "stale", "partial", "not_comparable")

CODE_RE = re.compile(r"^\d{6}$")


class ContractError(ValueError):
    """观测不满足契约（代码/日期/数值不合法）。"""


def norm_date(value) -> str | None:
    """把 20261208 / 2026-12-08 / 2026/12/08 统一成 2026-12-08。"""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    digits = re.sub(r"[^0-9]", "", text)
    if len(digits) != 8:
        return None
    try:
        return date(int(digits[:4]), int(digits[4:6]), int(digits[6:8])).isoformat()
    except ValueError:
        return None


def to_float(value) -> float | None:
    if value is None:
        return None
    text = str(value).strip().replace(",", "")
    if not text or text in ("-", "--", "None", "null"):
        return None
    try:
        out = float(text)
    except ValueError:
        return None
    if out != out:  # NaN
        return None
    return out


@dataclass(frozen=True)
class NavObservation:
    vendor: str
    source_id: str
    code: str
    nav_date: str
    observed_at: str
    raw_sha256: str
    nav_kind: str = "unit_nav"
    unit_nav: float | None = None
    acc_nav: float | None = None
    gain_per: float | None = None
    growth_pct: float | None = None
    upstream_date: str | None = None
    share_class: str | None = None
    name: str | None = None
    parser_version: str = PARSER_VERSION
    date_evidence: str = "upstream_business_date"
    is_official: bool = False
    is_refetch: bool = False
    value_kind: str = "official_nav"
    quality: str = "ok"
    note: str | None = None
    extras: dict = field(default_factory=dict)

    def __post_init__(self):
        if not CODE_RE.match(self.code or ""):
            raise ContractError("基金代码必须是 6 位数字：%r" % (self.code,))
        if norm_date(self.nav_date) != self.nav_date:
            raise ContractError("nav_date 必须是 YYYY-MM-DD：%r" % (self.nav_date,))
        if self.nav_kind not in NAV_KINDS:
            raise ContractError("未知 nav_kind：%r" % (self.nav_kind,))
        if self.nav_kind == "unit_nav":
            if self.unit_nav is None or not self.unit_nav > 0:
                raise ContractError("%s 单位净值必须为正数：%r" % (self.code, self.unit_nav))
        else:
            if self.gain_per is None:
                raise ContractError("%s 货币基金必须给 gain_per（万份收益）" % self.code)
        if self.value_kind not in VALUE_KINDS:
            raise ContractError("未知 value_kind：%r" % (self.value_kind,))
        for _name in ("unit_nav", "acc_nav", "gain_per"):
            _v = getattr(self, _name)
            if isinstance(_v, float) and _v != _v:
                raise ContractError("%s %s 不能是 NaN" % (self.code, _name))
            if isinstance(_v, float) and _v in (float("inf"), float("-inf")):
                raise ContractError("%s %s 不能是 Infinity" % (self.code, _name))
        if self.date_evidence not in DATE_EVIDENCE:
            raise ContractError("未知 date_evidence：%r" % (self.date_evidence,))
        if self.quality not in QUALITY:
            raise ContractError("未知 quality：%r" % (self.quality,))
        if not self.raw_sha256 or len(self.raw_sha256) != 64:
            raise ContractError("raw_sha256 必须是 sha256 十六进制")
        if not self.observed_at:
            raise ContractError("observed_at 不能为空")
        if self.upstream_date is not None and self.upstream_date != self.nav_date:
            # 上游自报日期与正式净值所属日期不同：允许，但必须显式标注，禁止悄悄吞掉
            if self.quality == "ok":
                raise ContractError("upstream_date 与 nav_date 不同时必须标注 quality")

    @property
    def identity(self) -> tuple:
        return (self.code, self.vendor, self.nav_date)

    @property
    def value(self) -> float | None:
        return self.unit_nav if self.nav_kind == "unit_nav" else self.gain_per

    def row(self) -> dict:
        return {
            "vendor": self.vendor, "source_id": self.source_id, "code": self.code,
            "nav_date": self.nav_date, "nav_kind": self.nav_kind,
            "unit_nav": self.unit_nav, "acc_nav": self.acc_nav,
            "gain_per": self.gain_per, "growth_pct": self.growth_pct,
            "upstream_date": self.upstream_date, "observed_at": self.observed_at,
            "raw_sha256": self.raw_sha256, "parser_version": self.parser_version,
            "date_evidence": self.date_evidence, "is_official": int(self.is_official),
            "value_kind": self.value_kind,
            "is_refetch": int(self.is_refetch), "quality": self.quality,
            "share_class": self.share_class, "name": self.name, "note": self.note,
        }


def sha256_hex(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")
