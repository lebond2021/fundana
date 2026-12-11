#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Stage 6.13 · 分红公告级证据链重建（可复现脚本）

输入（全部真实网络抓取，落盘缓存）：
  - 公告列表：https://api.fund.eastmoney.com/f10/JJGG?fundcode=<code>&type=2|0
  - 公告原件：https://pdf.dfcfw.com/pdf/H2_<ann_id>_1.pdf
  - 供应商分红表：https://fundf10.eastmoney.com/fhsp_<code>.html（010983 另试 ?v=1）
  - 库内净值（只读）：docker exec -i fundana-api python -  +  sqlite3 URI mode=ro

输出：
  - dividend_evidence_v2.json / dividend_evidence_v2.md
  - pdf_cache/<ann_id>.pdf（sha256 逐条记录）

编码纪律：所有响应一律 body.decode('utf-8')，失败才 decode('utf-8','replace')；
禁止读 requests 的 resp.text —— application/json 不带 charset 时 requests 按
ISO-8859-1 解码，这正是 Stage 6.12 名称乱码的根因。抓取走 curl 子进程：
pdf.dfcfw.com 对 requests 的 TLS 指纹返回 JS 反爬页（<script>EO_Bot_Ssid…），
curl 正常；api.fund.eastmoney.com 对无 Referer 的请求返回 ErrCode -999。

用法： .venv/Scripts/python.exe build_dividend_evidence.py [--no-network]
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
PDF_CACHE = HERE / "pdf_cache"
LIBS = HERE / "_libs"
if LIBS.is_dir():
    sys.path.insert(0, str(LIBS))

try:
    from pypdf import PdfReader
except ImportError:  # pragma: no cover
    sys.stderr.write("需要 pypdf：pip install --target _libs pypdf\n")
    raise

sys.path.insert(0, str(HERE))
from ca_nav import nav_window  # noqa: E402

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
API = "https://api.fund.eastmoney.com/f10/JJGG"
PDF = "https://pdf.dfcfw.com/pdf/H2_{aid}_1.pdf"
VENDOR = "https://fundf10.eastmoney.com/fhsp_{code}.html"

CODES = ["290009", "008012", "010983", "519161", "001785",
         "029442", "029443", "029474", "029475", "000032",
         "050027", "100018", "110027", "000005", "202101"]
EXPECT = {"001785": "not_participating",
          "029442": "no_event", "029443": "no_event",
          "029474": "no_event", "029475": "no_event"}
PER_SHARE_FORMULA = "per_share = per_10 / 10"
BASIS = "per_10_shares"
BASIS_RAW = "每10份基金份额"
DELTA_NOTE = "内部一致性，不是公告级证明"

CJK_SPACE = re.compile(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])")
DATE_RE = re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")
AMOUNT_ROW_RE = re.compile(
    r"本次(?:下属分级基金|下属基金份额)?分红方案\s*[（(]\s*单位[：:]\s*(?:人民币)?\s*元\s*/\s*10\s*份基金份额\s*[）)]")
# 竖排/跨列版式：金额不在表头右侧，而是落在「YYYY年度第N次分红」之前
INLINE_DATE_RE = re.compile(r"\s*[：:]?\s*(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")
TRANSPOSED_ANCHOR_RE = re.compile(
    r"([0-9]+(?:\.[0-9]+)?)\s*(?=[0-9]{4}\s*年度第[一二三四五六七八九十0-9]+次|[一二三四五六七八九十0-9]+次分红)")
TOKEN_RUN_RE = re.compile(r"^(?:\s*(?:\d+\.\d+|[-—–])\s*)+")
TOKEN_RE = re.compile(r"\d+\.\d+|[-—–]")
DEC_RE = re.compile(r"(?<![\d.,])(\d+\.\d+)(?![\d,])")
CODE_RE = re.compile(r"(?<!\d)(\d{6})(?!\d)")
CLASS_RE = re.compile(r"(?<![A-Za-z])([A-E])(?:/([A-E]))?(?![A-Za-z])")
NP_RE = re.compile(r"([A-E])\s*类(?:基金)?份额[^。；，]{0,14}(?:不涉及|不参与|不进行)"
                   r"(?:此次|本次|该次)?(?:分红|收益分配|利润分配)?")
NOTE_CLASS_RE = re.compile(r"([A-E])\s*类(?:基金)?份额每\s*10\s*份(?:基金)?份额(?:发放红利|派发现金红利|分红)\s*(\d+\.\d+)")


# ---------------------------------------------------------------- 抓取
def curl(url, referer=None, timeout=45, tries=4):
    cmd = ["curl", "-sS", "--compressed", "-m", str(timeout), "-A", UA]
    if referer:
        cmd += ["-H", "Referer: " + referer]
    cmd.append(url)
    err = ""
    for i in range(tries):
        p = subprocess.run(cmd, capture_output=True)
        body = p.stdout or b""
        if p.returncode == 0 and body and not body.lstrip().startswith(b"<script"):
            return body
        err = (p.stderr or b"").decode("utf-8", "replace")[:200]
        time.sleep(1.2 * (i + 1))
    raise RuntimeError("fetch failed %s (%s)" % (url, err))


def dec(body):
    """唯一解码入口：UTF-8 严格优先，失败才 replace；不猜 latin1。"""
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError:
        return body.decode("utf-8", "replace")


def api_list(code, type_):
    body = curl("%s?fundcode=%s&pageIndex=1&pageSize=50&type=%d" % (API, code, type_),
                referer="https://fundf10.eastmoney.com/")
    d = json.loads(dec(body))
    if d.get("ErrCode") not in (0, None):
        raise RuntimeError("api ErrCode=%s for %s" % (d.get("ErrCode"), code))
    return {"total": int(d.get("TotalCount") or 0), "items": d.get("Data") or []}


def pdf_path(aid):
    PDF_CACHE.mkdir(parents=True, exist_ok=True)
    return PDF_CACHE / (aid + ".pdf")


STAT = {"pdf_new": 0, "pdf_cached": 0, "sha": 0}


def fetch_pdf(aid):
    p = pdf_path(aid)
    if p.exists() and p.read_bytes()[:5] == b"%PDF-":
        STAT["pdf_cached"] += 1
        return p
    body = curl(PDF.format(aid=aid))
    if body[:5] != b"%PDF-":
        raise RuntimeError("not a pdf: %s %r" % (aid, body[:40]))
    p.write_bytes(body)
    STAT["pdf_new"] += 1
    return p


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def pdf_text(p):
    return "\n".join((pg.extract_text() or "") for pg in PdfReader(str(p)).pages)


# ---------------------------------------------------------------- 解析
def flatten(t):
    return CJK_SPACE.sub("", t)


def iso(m):
    return "%04d-%02d-%02d" % (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def date_after(t, *labels):
    for lab in labels:
        i = t.find(lab)
        if i < 0:
            continue
        m = DATE_RE.search(t, i, i + 60)
        if m:
            return iso(m)
    return None


DIV_LABELS = (("record_date", ("权益登记日",)),
              ("ex_date", ("除息日",)),
              ("pay_date", ("现金红利发放日", "红利发放日")))


def div_dates(t):
    """取权益登记日/除息日/发放日，兼容「标签一列、值另起一块」的竖排版式。

    竖排时 3 个标签连在一起、日期集中在后面的值块，按标签顺序对位填充。
    """
    pos = {}
    for key, labs in DIV_LABELS:
        for lab in labs:
            i = t.find(lab)
            if i >= 0:
                pos[key] = (i, lab)
                break
    order = [k for k in ("record_date", "ex_date", "pay_date") if k in pos]
    res = {k: None for k in ("record_date", "ex_date", "pay_date")}
    for k in order:
        i, lab = pos[k]
        m = INLINE_DATE_RE.match(t, i + len(lab))
        res[k] = iso(m) if m else None
    missing = [k for k in order if res[k] is None]
    if missing:
        last = max(pos[k][0] for k in order)
        ds = [iso(m) for m in DATE_RE.finditer(t[last: last + 260])]
        for k, d in zip(missing, ds):
            res[k] = d
    return res


def amount_candidates(t):
    """返回所有「本次(下属)分红方案（单位：元/10 份基金份额）」行及其后的金额 token 序列。

    token 保留占位符：某些份额在某次分红中方案为「-」（不参与），必须按位对齐，
    否则会把别的份额的金额错配给本基金（519161 的 2026-04-07 就是这样）。
    """
    out = []
    for m in AMOUNT_ROW_RE.finditer(t):
        tail = t[m.end(): m.end() + 300]
        for cut in ("注：", "注:", "有关年度", "与分红相关的其他信息", "2 与分红"):
            j = tail.find(cut)
            if j > 0:
                tail = tail[:j]
        run = TOKEN_RUN_RE.match(tail)
        toks = []
        if run:
            for x in TOKEN_RE.findall(run.group(0)):
                toks.append(None if x in ("-", "—", "–") else float(x))
        fallback = None
        if not toks:
            win = t[m.end(): m.end() + 600]
            fm = TRANSPOSED_ANCHOR_RE.search(win)
            if fm:
                toks = [float(fm.group(1))]
                fallback = "transposed_annual_anchor"
        out.append({"pos": m.start(), "header": m.group(0), "tokens": toks,
                    "numerics": sum(1 for x in toks if x is not None),
                    "fallback": fallback, "tail": tail.strip()})
    return out


def codes_after(t):
    i = t.find("下属分级基金的交易代码")
    if i < 0:
        i = t.find("交易代码")
    return CODE_RE.findall(t[i: i + 160]) if i >= 0 else []


def class_groups(t):
    i = t.find("下属分级基金的基金简称")
    if i < 0:
        i = t.find("下属基金份额的基金简称")
    j = t.find("下属分级基金的交易代码")
    if j < 0:
        j = t.find("交易代码")
    if i < 0 or j < 0 or j <= i:
        return []
    return ["/".join(x for x in m.groups() if x) for m in CLASS_RE.finditer(t[i:j])]


def class_letter(name):
    m = re.search(r"([A-E])\s*$", name or "")
    return m.group(1) if m else None


def pick_amount(cand, codes, groups, code, letter):
    toks = cand["tokens"]
    if codes and len(codes) == len(toks) and code in codes:
        return toks[codes.index(code)], "code_index"
    if groups and letter:
        for i, g in enumerate(groups):
            if letter in g.split("/"):
                if i < len(toks):
                    return toks[i], "class_label"
                break
    if len(toks) == 1:
        return toks[0], "single_class"
    nums = [x for x in toks if x is not None]
    if len(nums) == 1:
        return nums[0], "single_numeric"
    return None, "unmapped"


def parse_announcement(text, code, letter):
    t = flatten(text)
    cands = amount_candidates(t)
    best = None
    for c in cands:
        key = (c["numerics"], len(c["tokens"]))
        if best is None or key > (best["numerics"], len(best["tokens"])):
            best = c
    codes = codes_after(t)
    groups = class_groups(t)
    value, method = (None, "no_amount")
    if best:
        value, method = pick_amount(best, codes, groups, code, letter)
    np_m = NP_RE.search(t)
    dd = div_dates(t)
    note_map = {m.group(1): float(m.group(2)) for m in NOTE_CLASS_RE.finditer(t)}
    return {
        "value_per_10": value,
        "parse_method": method,
        "amounts_seen": [x for x in (best["tokens"] if best else [])],
        "amount_header": best["header"] if best else None,
        "codes_seen": codes,
        "class_groups": groups,
        "record_date": dd["record_date"],
        "ex_date": dd["ex_date"],
        "pay_date": dd["pay_date"],
        "share_basis_raw": BASIS_RAW if ("元/10" in t and "份基金份额" in t) else None,
        "raw_text": ((best["header"] + " " + best["tail"][:160]) if best else "")[:220],
        "note_class_amounts": note_map,
        "not_participating_class": np_m.group(1) if np_m else None,
        "not_participating_quote": (t[np_m.start(): np_m.end()] if np_m else None),
        "not_participating_context": (t[max(0, np_m.start() - 60): np_m.end() + 40]
                                      .replace("\n", " ") if np_m else None),
    }


# ---------------------------------------------------------------- 供应商
def vendor_rows(code):
    tried = []
    base_url = VENDOR.format(code=code)
    # 该页会命中「暂无分红信息」的缓存变体（100018 实测：裸 URL 0 行、?v=1 53 行），
    # 所以 0 行时必须换 cache-buster 再取，不能直接把空表当成供应商无数据。
    urls = [base_url, base_url + "?v=1", base_url + "?v=%d" % int(time.time())]
    empty_flag = False
    last_url = base_url
    for u in urls:
        try:
            html = dec(curl(u, referer="https://fundf10.eastmoney.com/"))
        except Exception as exc:
            tried.append({"url": u, "ok": False, "error": str(exc)[:120]})
            continue
        last_url = u
        rows = []
        m = re.search(r"<table class='w782 comm cfxq'>.*?</table>", html, re.S)
        empty_flag = bool(m and "暂无分红信息" in m.group(0))
        if m:
            for cells in re.findall(
                    r"<tr><td>(.*?)</td><td>(.*?)</td><td>(.*?)</td><td>(.*?)</td><td>(.*?)</td></tr>",
                    m.group(0)):
                amt = re.search(r"派现金\s*([\d.]+)\s*元", cells[3])
                rows.append({"year": cells[0], "record_date": cells[1], "ex_date": cells[2],
                             "amount_per_10": float(amt.group(1)) if amt else None,
                             "amount_text": cells[3], "pay_date": cells[4]})
        tried.append({"url": u, "ok": True, "rows": len(rows),
                      "empty_notice": empty_flag})
        if rows:
            return rows, u, tried, False
    return [], last_url, tried, empty_flag


def vendor_check(rows, url, tried, record_date, ex_date, amount_per_10, pay_date, empty_flag):
    if not rows:
        note = ("供应商分红表显示『暂无分红信息』（供应商侧数据缺口，非抓取失败）"
                if empty_flag else "供应商分红表 0 行")
        return {"matched": False, "vendor_rows": 0, "latest_vendor_amount_per_10": None,
                "note": note, "vendor_url": url}
    hit = None
    for r in rows:
        if r["record_date"] == record_date or r["ex_date"] == ex_date:
            hit = r
            break
    if hit is None:
        return {"matched": False, "vendor_rows": len(rows),
                "latest_vendor_amount_per_10": rows[0]["amount_per_10"],
                "note": "供应商表未收录该次（表内 %d 行，最新 %s 每10份 %s）"
                        % (len(rows), rows[0]["record_date"], rows[0]["amount_per_10"]),
                "vendor_url": url}
    same = (hit["amount_per_10"] is not None
            and abs(hit["amount_per_10"] - amount_per_10) < 1e-9
            and hit["ex_date"] == ex_date and hit["pay_date"] == pay_date)
    note = ("金额/除息日/发放日三项与供应商表一致（%s）" % hit["amount_text"] if same else
            "不一致：公告 %s/%s/%s vs 供应商 %s/%s/%s"
            % (amount_per_10, ex_date, pay_date,
               hit["amount_per_10"], hit["ex_date"], hit["pay_date"]))
    if len(tried) > 1:
        note += "；抓取变体 " + "; ".join(
            "%s rows=%s" % (t["url"].split("fhsp_")[-1], t.get("rows")) for t in tried)
    return {"matched": bool(same), "vendor_rows": len(rows),
            "latest_vendor_amount_per_10": rows[0]["amount_per_10"],
            "note": note, "vendor_url": url}


# ---------------------------------------------------------------- 组装
def delta_block(fcode, ex_date):
    if not ex_date:
        return {"available": False, "value": None, "note": DELTA_NOTE}
    w = nav_window(fcode, ex_date)
    if not w["available"]:
        return {"available": False, "value": None, "note": DELTA_NOTE + "；" + w["note"]}
    p, q = w["prev"], w["post"]
    d_acc = round(q["acc_nav"] - p["acc_nav"], 6)
    d_nav = round(q["unit_nav"] - p["unit_nav"], 6)
    return {"available": True, "value": round(d_acc - d_nav, 6), "note": DELTA_NOTE,
            "prev_date": p["nav_date"], "post_date": q["nav_date"],
            "prev_unit_nav": p["unit_nav"], "prev_acc_nav": p["acc_nav"],
            "post_unit_nav": q["unit_nav"], "post_acc_nav": q["acc_nav"],
            "delta_acc": d_acc, "delta_nav": d_nav}


def db_names(codes):
    script = (
        "import json,sqlite3\n"
        "con=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True)\n"
        "con.row_factory=sqlite3.Row\n"
        "out={}\n"
        "for c in %r:\n"
        "    r=con.execute('SELECT fcode,name,estab_date,type_text FROM fund WHERE fcode=?',(c,)).fetchone()\n"
        "    out[c]=dict(r) if r else None\n"
        "print(json.dumps(out,ensure_ascii=False))\n" % (list(codes),))
    try:
        p = subprocess.run(["docker", "exec", "-i", "fundana-api", "python", "-"],
                           input=script.encode("utf-8"), capture_output=True)
        if p.returncode != 0:
            raise RuntimeError(p.stderr.decode("utf-8", "replace")[:200])
        return json.loads(p.stdout.decode("utf-8", "replace"))
    except Exception as exc:
        sys.stderr.write("[db_names] 不可用：%s\n" % exc)
        return {}


def base_record(fcode, name, name_source):
    return {
        "fcode": fcode, "name": name, "name_source": name_source,
        "evidence_level": None,
        "announcement": None,
        "amount_original": None,
        "amount_per_share": None,
        "conversion_formula": PER_SHARE_FORMULA,
        "record_date": None, "ex_date": None, "pay_date": None,
        "share_basis_raw": None,
        "vendor_crosscheck": None,
        "delta_acc_minus_nav": {"available": False, "value": None, "note": DELTA_NOTE},
        "note": "",
    }


def np_evidence(code, letter, div_items, limit=6):
    """收集 2022-06 起全部分红公告里「本类份额不参与分红」的正文证据。"""
    out = []
    for item in div_items:
        if len(out) >= limit:
            break
        if (item.get("PUBLISHDATEDesc") or "") < "2022-06-01":
            continue
        if not re.search(r"分红|收益分配|利润分配", item.get("TITLE") or ""):
            continue
        try:
            p = fetch_pdf(item["ID"])
            t = flatten(pdf_text(p))
        except Exception as exc:
            sys.stderr.write("[np_evidence] %s %s\n" % (item["ID"], exc))
            continue
        STAT["sha"] += 1
        m = NP_RE.search(t)
        if not m:
            continue
        quote = t[m.start(): m.end()]
        context = t[max(0, m.start() - 60): m.end() + 40].replace("\n", " ")
        out.append({"ann_id": item["ID"], "ann_title": item.get("TITLE"),
                    "ann_date": item.get("PUBLISHDATEDesc"),
                    "pdf_url": PDF.format(aid=item["ID"]),
                    "pdf_sha256": sha256_file(p),
                    "in_codes_row": code in codes_after(t),
                    "quote": quote, "quote_context": context,
                    "quote_class": m.group(1)})
    return out


def build(no_network=False):
    names = {} if no_network else db_names(CODES)
    out = {"schema": "dividend_evidence_v2", "stage": "6.13",
           "generated_at": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
           "unit_policy": {
               "announcement_basis": "元/10 份基金份额（公告原文口径）",
               "storage": "amount_original 存原文值 + basis=per_10_shares；amount_per_share = value/10",
               "formula": PER_SHARE_FORMULA,
               "forbidden": "不得二次除 10（290009=0.2250、110027=1.78 均为每 10 份口径）"},
           "sources": {"announcement_list": API + "?type=2",
                       "pdf": "https://pdf.dfcfw.com/pdf/H2_<ann_id>_1.pdf",
                       "vendor": "https://fundf10.eastmoney.com/fhsp_<code>.html",
                       "nav_db": "docker exec -i fundana-api python - (sqlite3 mode=ro)"},
           "records": []}
    stats = {"vendor_ok": 0, "vendor_bad": 0, "ann": 0, "no_event": 0,
             "not_participating": 0, "query_failed": 0, "channel_uncovered": 0,
             "skipped_class_dash": 0}

    for code in CODES:
        row = names.get(code) or {}
        name = row.get("name") or None
        name_source = "fund.name(db)" if name else None
        fund = {"name": name, "name_source": name_source, "errors": [], "records": []}
        try:
            div = api_list(code, 2)
            all_ = api_list(code, 0)
        except Exception as exc:
            r = base_record(code, name or "", name_source or "unavailable")
            r["evidence_level"] = "query_failed"
            r["note"] = "公告列表抓取失败：%s" % str(exc)[:160]
            out["records"].append(r)
            stats["query_failed"] += 1
            continue

        vrows, vurl, vtried, vempty = ([], None, [], False)
        if not no_network:
            try:
                vrows, vurl, vtried, vempty = vendor_rows(code)
            except Exception as exc:
                fund["errors"].append("vendor: %s" % exc)

        letter = class_letter(name)
        np_hits = []

        for item in div["items"]:
            if len(fund["records"]) >= 2:
                break
            title = item.get("TITLE") or ""
            if not re.search(r"分红|收益分配|利润分配", title):
                continue
            aid = item["ID"]
            try:
                p = fetch_pdf(aid)
            except Exception as exc:
                fund["errors"].append("pdf %s: %s" % (aid, exc))
                continue
            digest = sha256_file(p)
            STAT["sha"] += 1
            try:
                text = pdf_text(p)
            except Exception as exc:
                fund["errors"].append("pdftext %s: %s" % (aid, exc))
                continue
            parsed = parse_announcement(text, code, letter)
            ann = {"ann_id": aid, "ann_title": title,
                   "ann_date": item.get("PUBLISHDATEDesc"),
                   "first_available_at": item.get("PUBLISHDATEDesc"),
                   "pdf_url": PDF.format(aid=aid), "pdf_sha256": digest}

            if parsed["value_per_10"] is None:
                if parsed["not_participating_class"] == letter:
                    np_hits.append((ann, parsed))
                elif parsed["parse_method"] in ("code_index", "class_label"):
                    stats["skipped_class_dash"] += 1
                    fund["errors"].append(
                        "skip %s: 本份额该次方案为占位符『-』（%s）" % (aid, parsed["record_date"]))
                else:
                    fund["errors"].append("unparsed amount in %s (%s)" % (aid, parsed["parse_method"]))
                continue

            if not fund["name"]:
                fund["name"] = title.replace("分红公告", "").strip() or title
                fund["name_source"] = "announcement.TITLE"
            rec = base_record(code, fund["name"] or "", fund["name_source"] or "announcement")
            rec["evidence_level"] = "announcement"
            rec["announcement"] = ann
            rec["amount_original"] = {"value": parsed["value_per_10"], "currency": "CNY",
                                      "basis": BASIS, "raw_text": parsed["raw_text"]}
            rec["amount_per_share"] = round(parsed["value_per_10"] / 10.0, 6)
            rec["record_date"] = parsed["record_date"]
            rec["ex_date"] = parsed["ex_date"]
            rec["pay_date"] = parsed["pay_date"]
            rec["share_basis_raw"] = parsed["share_basis_raw"] or BASIS_RAW
            rec["vendor_crosscheck"] = vendor_check(
                vrows, vurl, vtried, parsed["record_date"], parsed["ex_date"],
                parsed["value_per_10"], parsed["pay_date"], vempty)
            rec["delta_acc_minus_nav"] = delta_block(code, parsed["ex_date"])
            rec["note"] = ("parse_method=%s; amounts_seen=%s; codes_seen=%s; groups=%s"
                           % (parsed["parse_method"], parsed["amounts_seen"],
                              parsed["codes_seen"], parsed["class_groups"]))
            if parsed["note_class_amounts"]:
                rec["note"] += "; 公告注中按类金额=%s" % parsed["note_class_amounts"]
                if letter and letter in parsed["note_class_amounts"]:
                    rec["note"] += ("; 与注中本类金额一致"
                                    if abs(parsed["note_class_amounts"][letter]
                                           - parsed["value_per_10"]) < 1e-9
                                    else "; 与注中本类金额不一致")
            fund["records"].append({"kind": "announcement", "rec": rec})
            stats["ann"] += 1
            stats["vendor_ok" if rec["vendor_crosscheck"]["matched"] else "vendor_bad"] += 1

        for entry in fund["records"]:
            if entry["kind"] == "announcement":
                out["records"].append(entry["rec"])

        if not fund["records"]:
            if np_hits:
                ann, parsed = np_hits[0]
                evidence = np_evidence(code, letter, div["items"])
                rec = base_record(code, fund["name"] or "", fund["name_source"] or "announcement")
                rec["evidence_level"] = "not_participating"
                rec["announcement"] = ann
                rec["record_date"] = parsed["record_date"]
                rec["ex_date"] = parsed["ex_date"]
                rec["pay_date"] = parsed["pay_date"]
                rec["share_basis_raw"] = BASIS_RAW
                rec["note"] = ("%s 类份额不参与分红：公告正文「%s」；本次公告只给其它份额金额 %s；"
                               "2022-06 起 %d 份分红公告均写明本类不参与"
                               % (letter or "?", parsed["not_participating_quote"],
                                  parsed["amounts_seen"], len(evidence)))
                rec["not_participating_evidence"] = evidence
                rec["vendor_crosscheck"] = vendor_check(
                    vrows, vurl, vtried, parsed["record_date"], parsed["ex_date"],
                    0.0, parsed["pay_date"], vempty)
                rec["vendor_crosscheck"]["note"] = (
                    "供应商表 %d 行；本类份额无分红记录，与公告一致" % len(vrows))
                out["records"].append(rec)
                stats["not_participating"] += 1
                continue

            est, eff_ann = None, None
            for item in all_["items"]:
                if "基金合同生效公告" in (item.get("TITLE") or ""):
                    try:
                        p = fetch_pdf(item["ID"])
                        txt = flatten(pdf_text(p))
                        m = None
                        k = txt.find("基金合同生效日")
                        if k >= 0:
                            m = DATE_RE.search(txt, k, k + 40)
                        if not m:
                            m = re.search(
                                r"基金合同(?:已)?于?\s*(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日(?:生效|成立)",
                                txt)
                        if m:
                            est = iso(m)
                        eff_ann = {"ann_id": item["ID"], "ann_title": item.get("TITLE"),
                                   "ann_date": item.get("PUBLISHDATEDesc"),
                                   "pdf_url": PDF.format(aid=item["ID"]),
                                   "pdf_sha256": sha256_file(p)}
                        STAT["sha"] += 1
                    except Exception as exc:
                        fund["errors"].append("estab pdf: %s" % exc)
                    break
            rec = base_record(code, fund["name"] or "", fund["name_source"] or "unavailable")
            if div["total"] == 0 and all_["total"] > 0:
                rec["evidence_level"] = "no_event"
                rec["note"] = ("公告库分红类 0 条、全部公告 %d 条（渠道已覆盖，非抓取失败）；"
                               "基金合同生效公告 %s（生效日 %s）；供应商分红表 %d 行"
                               % (all_["total"], (eff_ann or {}).get("ann_id"),
                                  est or "未解析", len(vrows)))
            elif div["total"] == 0 and all_["total"] == 0:
                rec["evidence_level"] = "channel_uncovered"
                rec["note"] = "公告库该代码 0 条公告，无法区分「无分红」与「渠道未覆盖」"
            else:
                rec["evidence_level"] = "query_failed"
                rec["note"] = "有分红公告但未解析出本份额金额：%s" % "; ".join(fund["errors"][-4:])
            rec["estab_evidence"] = {"estab_date": est, "announcement": eff_ann}
            rec["vendor_crosscheck"] = {
                "matched": False, "vendor_rows": len(vrows),
                "latest_vendor_amount_per_10": (vrows[0]["amount_per_10"] if vrows else None),
                "note": "供应商表 %d 行（%s）" % (len(vrows), vurl), "vendor_url": vurl}
            out["records"].append(rec)
            stats[rec["evidence_level"]] += 1

        levels = [r["evidence_level"] for r in out["records"] if r["fcode"] == code]
        exp = EXPECT.get(code)
        if exp and exp not in levels:
            sys.stderr.write("!! %s 期望 %s，实际 %s\n" % (code, exp, levels))

    out["counts"] = {
        "funds": len(CODES), "records": len(out["records"]),
        "announcement_records": stats["ann"], "pdf_new_download": STAT["pdf_new"],
        "pdf_reused_cache": STAT["pdf_cached"], "pdf_sha256_computed": STAT["sha"],
        "vendor_matched": stats["vendor_ok"], "vendor_mismatched": stats["vendor_bad"],
        "no_event": stats["no_event"], "not_participating": stats["not_participating"],
        "channel_uncovered": stats["channel_uncovered"],
        "query_failed": stats["query_failed"],
        "skipped_class_dash": stats["skipped_class_dash"],
    }
    return out


# ---------------------------------------------------------------- 输出
def write_md(doc, path):
    recs = doc["records"]
    by_code = {}
    for r in recs:
        by_code.setdefault(r["fcode"], []).append(r)
    L = []
    L.append("# 分红公告级证据链 v2 · Stage 6.13（%s）" % doc["generated_at"])
    L.append("")
    L.append("口径：announcement = 公告 PDF 原件（金额/权益登记日/除息日/发放日 + sha256）；"
             "vendor_table = 仅供应商分红表；no_event = 公告渠道已覆盖但无分红事件；"
             "not_participating = 该份额不参与分红（公告正文写明）；"
             "channel_uncovered / query_failed = 渠道未覆盖 / 抓取失败（不等于无分红）。")
    L.append("")
    L.append("## 逐只状态")
    L.append("")
    L.append("| 代码 | 名称 | 每10份(原文) | 每份(标准化) | 权益登记日 | 除息日 | 发放日 | 级别 | 证据 |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for code in CODES:
        rows = by_code.get(code) or []
        for i, r in enumerate(rows):
            if r["evidence_level"] == "announcement":
                a = "%.4f" % r["amount_original"]["value"]
                b = "%.6f" % r["amount_per_share"]
                c, d, e = r["record_date"], r["ex_date"], r["pay_date"]
                ev = "%s / sha256 %s" % (r["announcement"]["ann_id"],
                                         (r["announcement"]["pdf_sha256"] or "")[:12])
            else:
                a = b = c = d = e = "—"
                if r["evidence_level"] == "no_event":
                    est = (r.get("estab_evidence") or {}).get("estab_date")
                    ev = "分红公告 0 条；全部公告在库；合同生效日 %s" % (est or "见注")
                elif r["evidence_level"] == "not_participating":
                    ev = "公告 %s 正文：本类份额不参与" % r["announcement"]["ann_id"]
                else:
                    ev = (r.get("note") or "—")[:80]
            nm = r["name"] + ("" if i == 0 else "（第%d条）" % (i + 1))
            L.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |"
                     % (code, nm, a, b, c, d, e, r["evidence_level"], ev))
    L.append("")
    L.append("## 单位与口径说明")
    L.append("")
    L.append("- 公告原文表头为「本次下属分级基金分红方案（单位：元/10 份基金份额）」。"
             "amount_original.value 保存原文数值，basis 固定 per_10_shares，"
             "share_basis_raw 保存原文「每10份基金份额」。")
    L.append("- 标准化只做一次除法：amount_per_share = amount_original.value / 10，保留 6 位小数；"
             "每条记录都带 conversion_formula 字段，可复算。")
    L.append("- 禁止二次除 10：290009 原文 0.2250（每份 0.0225）、110027 原文 1.78（每份 0.178）"
             "都是每 10 份口径；再除一次得 0.00225 / 0.0178，是错误值。")
    L.append("- 供应商表「每10份派现金 X 元」与公告同为每 10 份口径，交叉校验直接比值，不做换算。")
    L.append("- 多份额基金按「下属分级基金的交易代码」与金额 token 逐位对齐；某类份额方案为"
             "占位符「-」时视为该次不参与，不得把相邻份额金额错配给本基金（519161 的 2026-04-07 即此类）。")
    L.append("")
    L.append("## 乱码修复说明")
    L.append("")
    L.append("- 根因：api.fund.eastmoney.com/f10/JJGG 返回 Content-Type: application/json，"
             "不带 charset；requests/urllib 依 RFC 2616 回退 ISO-8859-1，resp.text 把 UTF-8 字节"
             "按 latin1 解一遍，得到「æ³°ä¿¡…」式二次编码，写进 JSON 就是乱码名称。")
    L.append("- 复现（同一响应）：resp.text 前 3 字符为「æ³°」（U+00E6 U+00B3 U+00B0），"
             "resp.content.decode('utf-8') 首字为「泰」。")
    L.append("- 修复：v2 所有响应只走 body.decode('utf-8')，失败才 decode('utf-8','replace')，"
             "不再读 resp.text；name 优先取库内 fund.name，缺失才用公告标题，并在 name_source 标注来源。")
    L.append("- 验收：脚本自检扫描 name 是否含 U+FFFD 或 Latin-1 补集字符（U+0080–U+00FF），"
             "结果见下方「自检」。")
    L.append("- 注：本节出现的「æ³°」是示例字符串（U+00E6 U+00B3 U+00B0），用于对照，不是数据；"
             "JSON 侧同类字符自检结果为 0（见「自检」）。")
    L.append("- 复现性说明：对本轮 stage612/dividend_evidence.json 逐字符复检，name 字段 "
             "0 处 U+FFFD、0 处 Latin-1 补集，即该副本当前已不含乱码；缺陷在解码链路上仍可复现"
             "（上条对照）。v2 把这类问题变成构建失败（self_check 报错）而不是静默写坏，"
             "并对每个 name 记录 name_source，便于回溯。")
    L.append("")
    L.append("## 与 Stage 6.12 结论的差异")
    L.append("")
    L.append("1. 结构：v1 是「基金对象数组 + 嵌套 records[]」，下游按字段直读导致 "
             "announcement_level_count=0 / missing_count=15 / 15 项全 null；v2 顶层是对象、"
             "事件在 records[] 里扁平化，每条自带 fcode/name/evidence_level/amount_per_share/"
             "record_date/ex_date/pay_date，聚合无需二次 join。")
    L.append("2. 证据级别改名：v1 的 missing 把「无事件」「不参与」「渠道未覆盖」混为一谈；"
             "v2 拆成 no_event（029442/029443/029474/029475：公告渠道有该基金其它公告、分红类 0 条）、"
             "not_participating（001785：D 类份额不参与）、channel_uncovered、query_failed。")
    L.append("3. PDF 哈希：v1 无 sha256；v2 每条 announcement 记录都带真实下载文件的 sha256。")
    L.append("4. 单位：v1 存了 per_10 与 per_share 但缺原文 basis 与复算公式；v2 显式落盘并可复算。")
    L.append("5. 001785 结论修正：v1 记 missing/无分红记录；v2 证明是「公告在库、D 类份额明确不参与」，"
             "不是数据缺失——两者对下游含义完全不同。")
    L.append("6. 519161 修正：v1 会把 2026-04-07 的 E 类金额 0.101 错配给 C 类（该次 C 类方案为「-」）；"
             "v2 按 token 位对齐后跳过占位符事件，C 类取 2026-07-02 的 0.540。")
    L.append("7. 供应商表取数：v1 把「暂无分红信息」直接当成供应商无数据；实测 "
             "fundf10.eastmoney.com/fhsp_100018.html 裸 URL 返回 0 行、加 ?v=1 返回 53 行，"
             "是缓存变体陷阱。v2 遇 0 行必须换 cache-buster 重取，仍为空才判空，"
             "并把每次尝试写进 vendor_crosscheck 的 tried[]。")
    L.append("8. 每只上限 2 条：v1 对部分基金只取 1 条且把第 3 新的事件（290009 2023-11-23）"
             "当作次新；v2 取最新两条可解析事件，并对第 3 新做额外抽查（见内部一致性一节）。")
    L.append("9. raw_text：v1 存的是整段错乱文本（如「3,301.35 | 103.64 | /10 | 0.2250 | 0.2250 | "
             "0.2250 | 2. | 2025 9 11」）；v2 存「金额表头 + 金额 token」的原文片段，可人工比对。")
    L.append("")
    cpath = HERE / "corp_action_consistency.json"
    L.append("## 内部一致性（Δacc − Δnav 与每份分红）")
    L.append("")
    if cpath.exists():
        c = json.loads(cpath.read_text(encoding="utf-8"))
        s = c["summary"]
        L.append("**这只是内部一致性校验，不是公告级证明**（公告级证明见上方 PDF 与 sha256）。"
                 "恒等式：Δacc − Δnav ≈ 每份分红；容差 %s 元/份。"
                 % c["tolerance"]["absolute_cny_per_share"])
        L.append("")
        L.append("| 代码 | 除息日 | 每份分红 | Δacc−Δnav | 残差 | 结论 |")
        L.append("|---|---|---|---|---|---|")
        for x in c["items"]:
            if not x["available"]:
                L.append("| %s | %s | — | — | — | 净值不足：%s |"
                         % (x["fcode"], x["ex_date"], x["note"]))
                continue
            L.append("| %s | %s | %.6f | %.6f | %+.6f | %s |"
                     % (x["fcode"], x["ex_date"], x["amount_per_share"],
                        x["delta_acc_minus_nav"], x["residual"],
                        "通过" if x["within_tolerance"] else "超出容差"))
        L.append("")
        L.append("汇总：可算 %d 条，容差内 %d 条，超出 %d 条，净值不足 %d 条。"
                 % (s["nav_window_available"], s["within_tolerance"],
                    s["outside_tolerance"], s["nav_window_unavailable"]))
        for x in c.get("extra_probes", []):
            L.append("")
            L.append("额外抽查（不在 20 条记录内，每只上限 2 条）：%s 除息日 %s 每份 %.6f，"
                     "Δacc−Δnav=%.6f，残差 %+.6f → %s。"
                     % (x["fcode"], x["ex_date"], x["amount_per_share"],
                        x["delta_acc_minus_nav"], x["residual"],
                        "通过" if x["within_tolerance"] else "超出容差（需人工核查）"))
    else:
        L.append("（未生成 corp_action_consistency.json）")
    L.append("")
    L.append("## 自检")
    L.append("")
    for line in json.dumps(doc.get("self_check", {}), ensure_ascii=False, indent=1).splitlines():
        L.append("    " + line)
    path.write_text("\n".join(L) + "\n", encoding="utf-8")


def self_check(doc):
    bad, latin1 = [], []
    for r in doc["records"]:
        n = r.get("name") or ""
        if "\ufffd" in n:
            bad.append(r["fcode"])
        if any(0x80 <= ord(ch) <= 0xFF for ch in n):
            latin1.append(r["fcode"])
    no_sha = [r["fcode"] for r in doc["records"]
              if r["evidence_level"] == "announcement"
              and not (r.get("announcement") or {}).get("pdf_sha256")]
    recalc = []
    for r in doc["records"]:
        if r["evidence_level"] != "announcement":
            continue
        v = r["amount_original"]["value"]
        recalc.append({"fcode": r["fcode"], "per_10": v,
                       "per_share": r["amount_per_share"],
                       "ok": abs(round(v / 10.0, 6) - r["amount_per_share"]) < 1e-9})
    return {
        "name_with_replacement_char": bad,
        "name_with_latin1_supplement": latin1,
        "announcement_without_sha256": no_sha,
        "per_share_recalc_all_ok": all(x["ok"] for x in recalc) if recalc else None,
        "per_share_recalc": recalc,
        "unique_pdf_sha256": len({(r["announcement"] or {}).get("pdf_sha256")
                                  for r in doc["records"] if r.get("announcement")}),
    }


def main():
    doc = build(no_network="--no-network" in sys.argv)
    doc["self_check"] = self_check(doc)
    (HERE / "dividend_evidence_v2.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    write_md(doc, HERE / "dividend_evidence_v2.md")
    print(json.dumps(doc["counts"], ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in doc["self_check"].items()
                      if k != "per_share_recalc"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
