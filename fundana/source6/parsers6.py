"""Stage 6 四个候选源的解析器。输入原始 bytes，输出 NavObservation 列表。

每个解析器都必须回答三件事：净值所属日期从哪个字段来、单位/累计净值怎么取、
缺失或异常时返回什么（返回空列表 + 抛 ParseError，绝不猜日期）。
"""
from __future__ import annotations

import json
import re
from datetime import datetime

from .contracts import (ContractError, NavObservation, norm_date, now_iso,
                        sha256_hex, to_float)


class ParseError(ValueError):
    """响应存在但无法按契约解析。"""


def _decode(body: bytes, encoding: str = "utf-8") -> str:
    if isinstance(body, str):
        return body
    for enc in (encoding, "utf-8", "gb18030"):
        try:
            return body.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ParseError("无法解码响应")


# ---------------------------------------------------------------- 腾讯最新净值

TX_JJ_RE = re.compile(r'v_jj(\d{6})="([^"]*)"')


def parse_tx_jj(body: bytes, *, code: str | None = None, observed_at: str | None = None,
                source_id: str = "tx_jj", is_refetch: bool = False) -> list[NavObservation]:
    """TX-01/TX-02：v_jj<code>="code~name~..~unit~acc~growth~date~"。

    字段位（实测）：0 代码 1 名称 2/3 占位 4 空 5 单位净值 6 累计净值
    7 日增长率 8 日期 9 空。名称是 GBK。
    """
    text = _decode(body, "gb18030")
    sha = sha256_hex(body)
    at = observed_at or now_iso()
    out = []
    skipped = []
    for m in TX_JJ_RE.finditer(text):
        fcode, payload = m.group(1), m.group(2)
        if code and fcode != code:
            continue
        parts = payload.split("~")
        if len(parts) < 9:
            skipped.append((fcode, "字段数不足 %d" % len(parts)))
            continue
        nav_date = norm_date(parts[8])
        if not nav_date:
            # 未披露净值的基金：日期为空。批量里出现这种行不能拖垮整批。
            skipped.append((fcode, "日期为空/无法解析"))
            continue
        unit, acc = to_float(parts[5]), to_float(parts[6])
        if unit is None or unit <= 0:
            skipped.append((fcode, "单位净值无效 %r" % parts[5]))
            continue
        out.append(NavObservation(
            vendor="tencent", source_id=source_id, code=fcode, nav_date=nav_date,
            observed_at=at, raw_sha256=sha, unit_nav=unit, acc_nav=acc,
            growth_pct=to_float(parts[7]), upstream_date=nav_date,
            name=parts[1] or None, date_evidence="upstream_business_date",
            is_refetch=is_refetch))
    if not out:
        raise ParseError("响应里没有可用 v_jj 记录（跳过 %d 行：%s）"
                         % (len(skipped), skipped[:3]))
    return out


# ---------------------------------------------------------------- 腾讯年内全量

TX_YEAR_RE = re.compile(r"fundNavAllYearData\s*=\s*(\{.*\})\s*;?\s*$", re.S)


def parse_tx_year_all(body: bytes, *, code: str, observed_at: str | None = None,
                      is_refetch: bool = False) -> list[NavObservation]:
    """TX-03：fundNavAllYearData={"code":"jj000003","data":[[yyyymmdd,unit,acc],...]}。

    没有日增长率、没有复权；日期是行内自带的 yyyymmdd（正式净值所属日）。
    """
    text = _decode(body, "utf-8")
    m = TX_YEAR_RE.search(text.strip())
    if not m:
        raise ParseError("TX-03 响应缺少 fundNavAllYearData")
    try:
        payload = json.loads(m.group(1))
    except ValueError as exc:
        raise ParseError("TX-03 JSON 解析失败：%s" % exc) from exc
    rows = payload.get("data") or []
    if not isinstance(rows, list) or not rows:
        raise ParseError("TX-03 data 为空")
    sha = sha256_hex(body)
    at = observed_at or now_iso()
    name = payload.get("name")
    out = []
    for row in rows:
        if not isinstance(row, list) or len(row) < 3:
            continue
        nav_date = norm_date(row[0])
        unit, acc = to_float(row[1]), to_float(row[2])
        if not nav_date or unit is None or unit <= 0:
            continue
        out.append(NavObservation(
            vendor="tencent", source_id="tx_year_all", code=code, nav_date=nav_date,
            observed_at=at, raw_sha256=sha, unit_nav=unit, acc_nav=acc,
            upstream_date=nav_date, name=name, date_evidence="upstream_business_date",
            is_refetch=is_refetch))
    if not out:
        raise ParseError("TX-03 没有可用净值行")
    out.sort(key=lambda o: o.nav_date)
    return out


# ---------------------------------------------------------------- 蛋卷历史

def parse_dj_history(body: bytes, *, code: str, observed_at: str | None = None,
                     is_refetch: bool = False) -> list[NavObservation]:
    """DJ-03：{"data":{"items":[{"date","nav","value","percentage"}]}}（倒序）。"""
    text = _decode(body, "utf-8")
    try:
        payload = json.loads(text)
    except ValueError as exc:
        raise ParseError("DJ-03 不是 JSON：%s" % exc) from exc
    data = payload.get("data") or {}
    items = data.get("items") or []
    if not isinstance(items, list) or not items:
        raise ParseError("DJ-03 items 为空（可能被限流或代码不存在）")
    sha = sha256_hex(body)
    at = observed_at or now_iso()
    out = []
    for item in items:
        nav_date = norm_date(item.get("date"))
        unit = to_float(item.get("nav"))
        if not nav_date or unit is None or unit <= 0:
            continue
        out.append(NavObservation(
            vendor="danjuan", source_id="dj_nav", code=code, nav_date=nav_date,
            observed_at=at, raw_sha256=sha, unit_nav=unit, acc_nav=to_float(item.get("value")),
            growth_pct=to_float(item.get("percentage")), upstream_date=nav_date,
            date_evidence="third_party_business_date", is_refetch=is_refetch))
    if not out:
        raise ParseError("DJ-03 没有可用净值行")
    out.sort(key=lambda o: o.nav_date)
    return out


# ---------------------------------------------------------------- 证监会 EID

def parse_eid_page(body: bytes, *, code: str, observed_at: str | None = None,
                   is_refetch: bool = False) -> list[NavObservation]:
    """EID-01：{"aaData":[...]}，每个估值日成对两行（一行无值，一行有值）。

    只有 valuationDate（正式净值所属日），**没有披露时间字段**（uploadDate/importDatetime 实测为空），
    所以 date_evidence 记 official_business_date，is_official=True。
    货币基金走 gainPer（万份收益），单位净值为空。
    """
    text = _decode(body, "utf-8")
    try:
        payload = json.loads(text)
    except ValueError as exc:
        raise ParseError("EID-01 不是 JSON：%s" % exc) from exc
    rows = payload.get("aaData") or []
    if not isinstance(rows, list):
        raise ParseError("EID-01 aaData 不是列表")
    sha = sha256_hex(body)
    at = observed_at or now_iso()
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        fcode = str(row.get("code") or "").strip()
        if fcode and fcode != code:
            continue
        nav_date = norm_date(row.get("valuationDate"))
        if not nav_date:
            continue
        unit = to_float(row.get("shareNetValue"))
        acc = to_float(row.get("totalNetValue"))
        gain = to_float(row.get("gainPer"))
        if unit is None or unit <= 0:
            if gain is None:
                continue  # 该日只有空壳行（母基金/未披露），跳过
            out.append(NavObservation(
                vendor="csrc", source_id="eid_fund", code=code, nav_date=nav_date,
                observed_at=at, raw_sha256=sha, nav_kind="money_market", gain_per=gain,
                upstream_date=nav_date, name=row.get("shortName") or None,
                date_evidence="official_business_date", is_official=True,
                is_refetch=is_refetch))
            continue
        out.append(NavObservation(
            vendor="csrc", source_id="eid_fund", code=code, nav_date=nav_date,
            observed_at=at, raw_sha256=sha, unit_nav=unit, acc_nav=acc,
            growth_pct=to_float(row.get("gainPerBai")), upstream_date=nav_date,
            name=row.get("shortName") or None, share_class=row.get("shortName") or None,
            date_evidence="official_business_date", is_official=True,
            is_refetch=is_refetch))
    if not out:
        raise ParseError("EID-01 该代码在窗口内没有披露值")
    # 同一 (code, date) 可能多份额：按 date 去重保留第一条有值的
    seen = {}
    for obs in out:
        seen.setdefault(obs.nav_date, obs)
    return [seen[k] for k in sorted(seen)]
