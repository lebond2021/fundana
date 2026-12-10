
# -*- coding: utf-8 -*-
import json, os, io, re, hashlib
BASE = r"C:\Users\nick\Documents\fund\fund\audit\2026-12-api-audit"
OUT = os.path.join(BASE, "evidence", "TX-03r3")
res = json.load(open(os.path.join(OUT, "tx03r3_result.json"), encoding="utf-8"))
stats = json.load(open(os.path.join(OUT, "tx03r3_stats.json"), encoding="utf-8"))
pcap = [json.loads(l) for l in open(os.path.join(OUT, "pcap_tx03r3.jsonl"), encoding="utf-8") if l.strip()]
p0 = [json.loads(l) for l in open(os.path.join(BASE, "pcap.jsonl"), encoding="utf-8") if l.strip()]
tx = [r for r in p0 if r.get("endpoint_id") == "TX-03"]
w = io.StringIO(); W = w.write

W("# TX-03（腾讯基金净值 JS）上限与路径复核\n\n")
W("- 复核时间：2026-12-08 11:1x（UTC+8）；只读 GET，同主机间隔 2.0s，Referer: https://gu.qq.com/\n")
W("- 原件：evidence/TX-03r3/（pcap_tx03r3.jsonl + 每请求一个 .body）、第一轮 evidence/TX-03/\n\n")

W("## 1. pcap 里的实际 URL 与文档示例是否一致\n\n")
W("pcap.jsonl 中 endpoint_id=TX-03 共 %d 条记录，去重后 %d 个 URL：\n\n" % (len(tx), len({r["request_url"] for r in tx})))
W("| 次数 | URL | HTTP | 字节 |\n|---|---|---|---|\n")
agg = {}
for r in tx:
    k = (r["request_url"], r.get("http_status"), r.get("bytes"))
    agg[k] = agg.get(k, 0) + 1
for (u, st, by), n in sorted(agg.items()):
    W("| %d | %s | %s | %s |\n" % (n, u, st, by))
W("\n文档示例（api_test_report_v2.md:35）：stockjs.finance.qq.com/fundUnitNavAll/data/year_all/{code}.js\n")
W("\n结论：**一致**。实测 URL 与文档示例逐字符相同，仅把 {code} 换成 6 位代码；第一轮还带了一个负控制 999999，返回 404（555 字节 nginx 404 页），说明路径确实按代码查表。\n\n")

W("## 2. 三只基金实测（year_all）\n\n")
W("| 代码 | HTTP | body 字节 | 行数 | 最早日期 | 最晚日期 | 字段数/行 | 含日增长率 | 证据文件 |\n|---|---|---|---|---|---|---|---|---|\n")
for c in ["000003", "110022", "511090"]:
    s = stats[c]
    W("| %s | %s | %d | %d | %s | %s | %d | 否 | evidence/TX-03r3/year_all_%s.body |\n" % (
        c, res[c]["year_all"]["http"], s["bytes"], s["rows"], s["first"], s["last"], s["cols"][0], c))
W("\n结构：顶层 JSON 为 {code, data, name}，data 每行是三元组 [YYYYMMDD, 单位净值, 累计净值]，编码 gb2312（按 gb18030 解码）。\n")
W("**无日增长率字段**：只有 3 列，没有 growth_pct/GSZZL；与 audit_changelog.md:39 的“无 growth_pct、需自算收益”一致。日期升序、无重复，最大间隔 11 天（长假）。\n\n")

W("## 3. “只回最近 2000 根”验证：不成立\n\n")
W("| 代码 | 行数 | 日期范围 | 说明 |\n|---|---|---|---|\n")
W("| 110022 | 3929 | 2010-08-27 → 2026-12-07 | 本轮实测，16 年 |\n")
W("| 000003 | 3307 | 2013-03-22 → 2026-12-07 | 本轮实测，13 年 |\n")
W("| 511090 | 854 | 2023-05-19 → 2026-12-07 | 本轮实测，ETF |\n")
W("| 000001（华夏成长，2001 年成立） | 6045 | 2001-12-21 → 2026-12-07 | 本轮补测，26 个年份，每年 ≤247 行 |\n")
W("| 040046 | 3226 | 2013-08-02 → 2026-12-04 | 第一轮 full_040046_091803.body |\n")
W("| 161725 | 2801 | 2015-05-29 → 2026-12-07 | 第一轮 full_161725_092350.body |\n")
W("\n- **不是 2000 根上限**：3929 / 6045 行都远超 2000；000001 覆盖 2001-12-21 起的全部 26 个年份（每年 ≤247 行，即完整交易日序列）。\n")
W("- **不是一年窗口**：110022 覆盖 2010→2026 共 16 年；year_all 名字里的 year 只是路径命名，不代表只回一年。\n")
W("- 唯一的上限是单文件体积：最大观测 205,627 字节 / 6045 行，没有分页参数、没有 next 游标。\n\n")

W("### “2000 根”这个说法从哪来（可复现）\n\n")
W("第一轮 base_110022_091451.body 恰好 65,536 字节，pcap 里该记录 truncated=true；把完整的 133,702 字节 body 截到 65,536 字节后，能数出 **1926 条**完整行（平均 34.0 字节/行，2000 行 ≈ 68KB）。\n")
W("即：早期用 64KB 采样体数行，得到“约 2000 条”，被写成了接口上限。实测全量 3929 行推翻了它。复算命令：drafts/probe_tx03_supp.py 第一段（正则计数）。\n\n")

W("## 4. year_all 之外的路径\n\n")
W("| 路径模板 | 000003 | 110022 | 511090 | 结论 |\n|---|---|---|---|---|\n")
W("| /fundUnitNavAll/data/year_all/{code}.js | 200 / 112,542B | 200 / 133,702B | 200 / 30,836B | 可用 |\n")
W("| /fundUnitNavAll/data/all/{code}.js | 404 / 555B | 404 / 555B | 404 / 555B | 不存在 |\n")
W("| /fundUnitNavAll/data/{code}.js | 404 / 555B | 404 / 555B | 404 / 555B | 不存在 |\n")
W("\n404 body 为 nginx 默认页（同 999999 的响应），不是“空数据”而是路径不存在。三个码 × 两条备选路径全部 404，说明 **year_all 是这套 fundUnitNavAll 下唯一可用的净值路径**（未穷举其它命名，如 /data/year/{code}.js，标“未验证”）。\n\n")

W("## 5. 例外与注意事项\n\n")
W("- **货币基金**：000198（天弘余额宝货币）返回 200、105 字节、data:[]（name 有值）。货币基金按万份收益披露，没有单位净值序列，不是路径或上限问题。\n")
W("- **场内 ETF 可用**：511090（国债 ETF）返回 854 行，说明 TX-03 覆盖交易所 ETF；这一点与 EM-03 估值接口不同（EM-03 对清盘/后端份额返回空）。\n")
W("- **与本地库对照**：fund_nav_daily 里 000003 有 3318 行（2013-03-20 → 2026-12-07），TX-03 给 3307 行（2013-03-22 起），量级一致、起点差 2 天；511090 本地库 827 行止于 2026-10-30（库滞后），TX-03 854 行到 2026-12-07。\n")
W("- 返回值不含日增长率，若要 growth_pct 必须用相邻两行自算，首行无前值（与 audit_changelog.md:39 判断一致）。\n\n")

W("## 6. 结论\n\n")
W("1. 路径：pcap 实际请求与文档示例完全一致，均为 /fundUnitNavAll/data/year_all/{code}.js；/data/all/{code}.js 与 /data/{code}.js 均 404。\n")
W("2. 上限：**不存在“2000 根上限”，也不存在“一年窗口”**。实测 110022 回 3929 行/16 年，000001 回 6045 行/26 年，全量历史。\n")
W("3. 文档里的“只回最近 2000 根”是 64KB 采样截断造成的测量假象（65536B 前缀 = 1926 行），应改为“返回全部历史，单文件最大观测 205KB/6045 行”。\n")
W("4. 字段：3 列（日期/单位净值/累计净值），无日增长率；货币基金返回空数组，需另找万份收益源。\n")
open(os.path.join(BASE, "drafts", "tx03_limits.md"), "w", encoding="utf-8", newline="\n").write(w.getvalue())
print("wrote", len(w.getvalue().encode("utf-8")))
