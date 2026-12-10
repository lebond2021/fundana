"""EID 证据二次分析（不再发请求）：区分"带净值的披露行"与"只有披露日期的行"。

第一轮 20 条 date_shift 全部判成 no_data，其实是解析器只认 shareNetValue 非空的行：
003572 这类基金 EID 返回 8 条 valuationDate 记录但 shareNetValue/totalNetValue 全空，
只能证明"该日披露过"，不能证明净值数值。这是 EID 的两个通道，必须分开记账。
"""
from __future__ import annotations
import json, pathlib, collections

BASE = pathlib.Path(__file__).resolve().parent


def scan(folder: pathlib.Path, label: str):
    stats = collections.Counter()
    per_file = []
    for f in sorted(folder.glob("*.html")):
        try:
            d = json.loads(f.read_text(encoding="utf-8", errors="replace"))
        except ValueError:
            stats["bad_json"] += 1
            continue
        rows = d.get("aaData") or []
        with_val, dates = 0, []
        for r in rows:
            v = r.get("shareNetValue") or r.get("totalNetValue") or ""
            g = r.get("gainPer") or ""
            d0 = (r.get("valuationDate") or "").strip()
            if d0:
                dates.append(d0)
            if (v and str(v).strip()) or (g and str(g).strip()):
                with_val += 1
        if with_val:
            stats["files_with_value"] += 1
        elif dates:
            stats["files_date_only"] += 1
        else:
            stats["files_empty"] += 1
        stats["records"] += len(rows)
        stats["records_with_value"] += with_val
        per_file.append({"file": f.name, "records": len(rows), "with_value": with_val,
                         "dates": sorted(set(dates))[:3], "ndates": len(set(dates))})
    print("== %s" % label)
    print("   files", len(per_file), dict(stats))
    for r in per_file[:6]:
        print("   ", r)
    return {"label": label, "stats": dict(stats), "files": per_file}


def main():
    out = {"arbiter": scan(BASE / "eid_evidence", "第一轮 54 只（窗口 11-20..12-09）"),
           "shift": scan(BASE / "eid_evidence_shift", "第二轮 20 只（date_a±10 天）")}
    (BASE / "eid_evidence_analysis.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("-> eid_evidence_analysis.json")


if __name__ == "__main__":
    main()
