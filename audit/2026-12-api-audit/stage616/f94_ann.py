# F-94：为 15 条 gap 候选抓公告列表 + 匹配期公告 PDF（只取新证据，复用 stage613/pdf_cache）
# 复用 stage613 的抓取/解析函数，避免第二套解析器。
import json, sys, hashlib, re
from pathlib import Path
from datetime import date, timedelta

HERE = Path(__file__).resolve().parent
S613 = HERE.parent / "stage613"
sys.path.insert(0, str(S613))
import build_dividend_evidence as B   # noqa: E402

OUT = HERE / "f94_ann.json"

# fcode -> (gap date, class letter or None)
CASES = {
    "000402": ("2026-11-27", "A"),
    "021220": ("2026-11-27", "D"),
    "008411": ("2026-11-24", "A"),
    "014721": ("2026-11-24", None),
    "022142": ("2026-11-23", "D"),
    "003039": ("2026-11-20", "A"),
    "007616": ("2026-11-18", "A"),
    "021430": ("2026-11-18", "E"),
    "015771": ("2026-11-12", None),
    "005019": ("2026-11-04", None),
    "021808": ("2026-11-03", "C"),
    "022413": ("2026-10-30", "D"),
    "016210": ("2026-10-23", "A"),
    "020569": ("2026-10-21", "A"),
    "020083": ("2026-10-19", "D"),
}

def d(s):
    y, m, dd = [int(x) for x in s.split("-")]
    return date(y, m, dd)

def sha(p):
    h = hashlib.sha256()
    h.update(Path(p).read_bytes())
    return h.hexdigest()

res = {}
for code, (exd, letter) in CASES.items():
    item = {"fcode": code, "gap_date": exd, "letter": letter}
    try:
        div = B.api_list(code, 2)
        allg = B.api_list(code, 0)
    except Exception as e:
        item["error"] = "api: %s" % e
        res[code] = item
        continue
    item["div_total"] = div["total"]
    item["all_total"] = allg["total"]
    lo, hi = d(exd) - timedelta(days=25), d(exd) + timedelta(days=4)
    cands, other = [], []
    for it in allg["items"]:
        pd_ = (it.get("PUBLISHDATEDesc") or "")[:10]
        try:
            pd0 = d(pd_)
        except Exception:
            continue
        if not (lo <= pd0 <= hi):
            continue
        title = it.get("TITLE") or ""
        rec = {"ann_id": it.get("ID"), "title": title, "publish": pd_,
               "category": it.get("NEWCATEGORY")}
        if re.search(r"分红|收益分配|利润分配", title):
            cands.append(rec)
        elif re.search(r"折算|拆分|份额变更|合并", title):
            other.append(rec)
    item["div_candidates"] = cands
    item["split_candidates"] = other
    parsed = []
    for rec in cands:
        try:
            p = B.fetch_pdf(rec["ann_id"])
            txt = B.pdf_text(p)
            pa = B.parse_announcement(txt, code, letter)
            pa.update({"pdf_path": str(p.relative_to(S613.parent.parent.parent)),
                       "pdf_sha256": sha(p),
                       "pdf_bytes": p.stat().st_size,
                       "text_len": len(txt),
                       "text_head": B.flatten(txt)[:1200]})
            parsed.append(pa)
        except Exception as e:
            parsed.append({"ann_id": rec["ann_id"], "error": str(e)})
    item["parsed"] = parsed
    res[code] = item
    print(code, "div_total", div["total"], "cands", len(cands), "split", len(other),
          "parsed", [ (p.get("value_per_10"), p.get("ex_date"), p.get("parse_method")) for p in parsed], flush=True)

OUT.write_text(json.dumps({"generated_at": "2026-12-12", "source": "eastmoney JJGG + pdf.dfcfw.com",
                           "cases": res, "pdf_stat": B.STAT}, ensure_ascii=False, indent=1), encoding="utf-8")
print("WROTE", OUT)
