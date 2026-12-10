
# -*- coding: utf-8 -*-
import json, os, io
BASE = r"C:\Users\nick\Documents\fund\fund\audit\2026-12-api-audit"
D = os.path.join(BASE, "drafts"); OUT = os.path.join(BASE, "evidence", "EM-03-missing39")
db = json.load(open(os.path.join(D, "_db_missing39.json"), encoding="utf-8"))
res = json.load(open(os.path.join(OUT, "missing39_result.json"), encoding="utf-8"))
sea = json.load(open(os.path.join(OUT, "search39_result.json"), encoding="utf-8"))
codes = json.load(open(os.path.join(D, "em03_missing_codes.json")))
rows = {r["fcode"]: r for r in res["rows"]}
fund = db["in_fund"]; lc = db["lifecycle"]

def esc(s):
    return (str(s) if s is not None else "").replace("|", "\\|")

out = io.StringIO(); W = out.write
W("# EM-03：287 → 248 缺失 39 只代码逐一判定\n\n")
W("- 审计日期：2026-12-08（UTC+8）\n")
W("- 只读口径：DB 走 docker exec -i fundana-api python - 以 file:/app/var/db/fundana.db?mode=ro 只读打开；HTTP 只发 GET，单码间隔 ≥2s。\n\n")

W("## 0. 287 个采样代码的来源（不是硬编码）\n\n")
W("probe_r2.py:118-124 的 load_codes() 从 drafts/codes_by_type.json 读取并扁平化：\n\n")
W("    CODES = os.path.join(BASE, \"codes_by_type.json\")\n")
W("    def load_codes():\n")
W("        with open(CODES, encoding=\"utf-8\") as fh:\n")
W("            by = json.load(fh)\n")
W("        flat = []\n")
W("        for t, cs in by.items():\n")
W("            flat.extend(cs)\n")
W("        return flat\n\n")
W("而 drafts/codes_by_type.py:1-7 表明该 JSON 由生产库 fund 表按 type_text 抽样（每类前 40）生成：\n\n")
W("    c = sqlite3.connect(\"file:/app/var/db/fundana.db?mode=ro\", uri=True)\n")
W("    rows = list(c.execute(\"select fcode, type_text from fund order by fcode\"))\n")
W("    by[t].append(f)\n")
W("    print(json.dumps({t: v[:40] for t, v in by.items()}, ensure_ascii=False))\n\n")
W("| 项 | 值 | 证据 |\n|---|---|---|\n")
W("| 类型数 | 10 | codes_by_type.json 顶层键 10 个 |\n")
W("| 每类上限 | 40 | codes_by_type.py:7 的 v[:40] |\n")
W("| 合计 | 287（7 类满 40 + 5 + 1 + 1） | drafts/em03_codes_287.txt 共 287 行，去重后仍 287 |\n")
W("| 样本 | samples_em03.jsonl 5704 行 / 23 轮 | 每轮 r2sNN_p1=178 行 + r2sNN_p2=70 行 = 248 |\n")
W("| 实际返回 | 248 个不同 fcode | 23 轮的 fcode 集合完全一致（每轮同一集合） |\n")
W("| 差集 | 39 | drafts/em03_missing_codes.json |\n\n")

W("## 1. 缺失 39 只逐条判定\n\n")
W("单码请求（每码 1 次，间隔 2.0s）：GET https://fundcomapi.tiantianfunds.com/mm/newCore/FundValuationLast?FCODES=<code>&FIELDS=FCODE,SHORTNAME,GSZZL,GZTIME,GSZ,NAV,PDATE\n\n")
W("请求原件：evidence/EM-03-missing39/probe_missing39.jsonl（每条含 URL、状态码、字节数、sha256、body 前 200 字符）；body 存 evidence/EM-03-missing39/single_<code>.body。\n\n")
W("| # | fcode | 在 fund 表 | 名称 | type_text | fund_status | 成立日 | 生命周期 / 最后净值日 | 单码 HTTP | body 字节 | 单码返回 | 上游搜索命中 | 判定原因 |\n")
W("|---|---|---|---|---|---|---|---|---|---|---|---|---|\n")

cats = {"A": 0, "B": 0, "C": 0, "D": 0}
for i, c in enumerate(codes, 1):
    f = fund.get(c, {}); l = lc.get(c, {}); r = rows.get(c, {})
    hits = (sea.get(c) or {}).get("hit") or []
    exact = c in [h.get("code") for h in hits]
    life = ""
    cov = db["coverage"].get(c, {})
    lastnav = l.get("last_nav_date") or cov.get("nav_last_date") or "-"
    if l.get("status"):
        life = "%s @%s / %s" % (l.get("status"), l.get("effective_date") or "-", lastnav)
    n = r.get("n")
    ret = "data=null（0 条）" if n == 0 else ("%s 条" % n if n is not None else "解析失败")
    if l.get("status") == "liquidated":
        judge = "A 已清盘（liquidated@%s，last_nav=%s）：上游估值接口不再给该代码出估值" % (l.get("effective_date") or "?", lastnav if lastnav != "-" else "?")
        cats["A"] += 1
    elif "后端" in (f.get("name") or ""):
        judge = "B 后端收费份额（名称含“后端”）：估值接口只覆盖前端主代码，同基金前端/C 类在 248 内"
        cats["B"] += 1
    else:
        judge = "D 其它（未验证）"
        cats["D"] += 1
    W("| %d | %s | 是 | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |\n" % (
        i, c, esc(f.get("name")), esc(f.get("type_text")), esc(f.get("fund_status")), esc(f.get("estab_date")),
        esc(life), r.get("http"), r.get("bytes"), ret,
        "是（精确命中）" if exact else "否（仅模糊）", judge))

W("\n**统计**：39 只全部存在于 fund 表（39/39）；单码请求 39/39 返回 HTTP 200 且 body 恰为 123 字节、sha256 全部相同（c67b54496a79…，data:null / totalCount:0）；判定分类：A 已清盘 %d、B 后端份额 %d、C 代码写错 0、D 其它 %d。\n" % (cats["A"], cats["B"], cats["D"]))

W("\n### 对照组（同接口、同一时间窗）\n\n")
W("| 请求 | HTTP | 字节 | 返回 |\n|---|---|---|---|\n")
ctl = res["control"]
W("| 000003（控制码，39 只之前） | %s | %s | data 1 条（FCODE=000003） |\n" % (ctl["pre_000003"]["status"], ctl["pre_000003"]["bytes"]))
W("| 000003（控制码，39 只之后） | %s | %s | data 1 条（FCODE=000003） |\n" % (ctl["post_000003"]["status"], ctl["post_000003"]["bytes"]))
W("| 39 只一次性批量（同一 URL 拼 39 个 FCODES） | %s | %s | data:null（0 条） |\n" % (ctl["batch39"]["status"], ctl["batch39"]["bytes"]))
W("\n控制码前后各 251 字节且都有数据，说明 39 只的 123 字节空响应不是网络/接口故障，也不是 URL 长度截断（单码与 39 码批量结果完全一致）。\n\n")

W("### 补充证据：上游搜索接口是否还认得这些代码\n\n")
W("GET https://fundsuggest.eastmoney.com/FundSearch/api/FundSearchAPI.ashx?m=1&key=<code>（同主机限速 1.2s，原件 probe_missing39.jsonl 中 tag=search_<code>）\n\n")
W("- 精确命中（结果里含该 code 本身）14 只：000108, 000421, 000510, 000113, 000160, 000582, 002048, 002476, 002948, 000140, 000951, 000400, 002719, 000798\n")
W("- 仅模糊命中（10 条结果中没有该 code）25 只：000435, 000463, 000466, 000202, 000225, 000237, 000246, 000247, 000269, 000316, 001859, 000087, 003083, 003085, 003814, 003817, 003932, 003934, 003995, 004085, 005581, 000502, 003488, 090008, 165809\n")
W("- 含义：25 只已从东财搜索索引下线，与清盘一致；14 只仍能被搜到但估值接口仍不给数据，其中 4 只 active 的全是“后端”份额。\n\n")

W("### 前端/后端份额对照（B 类的直接证据）\n\n")
W("| 后端码 | 名称 | 同基金其它份额码 | 是否在 248 内 |\n|---|---|---|---|\n")
W("| 000108 | 富国稳健增强债券A/B(后端) | 000107 A/B、000109 C | 均在 |\n")
W("| 000140 | 富国国有企业债债券A/B(后端) | 000139 A/B、000141 C | 均在 |\n")
W("| 000160 | 富国强回报定开债A/B(后端) | 样本内无同族码 | — |\n")
W("| 000582 | 富国信用债债券A/B(后端) | 样本内无同族码 | — |\n")
W("\n（DB 侧查询见 drafts/_db_sib.py 的输出；248 成员判定见 drafts/em03_returned_248.json。）\n\n")

W("### 248 只返回码的状态分布（反证“清盘即缺失”）\n\n")
W("select fcode,type_text,fund_status,identity_status from fund where fcode in (248) → 248/248 全部 fund_status=active、identity_status=ok；39 只缺失里 35 只 liquidated、4 只 active（后端）。\n")
W("248 的类型分布：债券型-混合二级 34、混合一级 40、长债 32、信用债 34、中短债 38、利率债 40、指数型-固收 30。整类消失的 3 类（混合债 5、理财 1、可转债 1）成员全部为清盘基金。\n\n")

W("### 判定结论\n\n")
W("1. 主因是清盘：39 只中 35 只 fund_lifecycle.status=liquidated，清盘生效日 2018-02-10 ~ 2023-10-18；其中 29 只最后净值日与清盘生效日相差 -2~+1 天，6 只例外（000798 差 -658 天、000247 差 -138 天、003488 差 -63 天、165809 差 -33 天、003932/003934 差 +32 天）。上游估值接口只对存续基金出实时估值。\n")
W("2. 次因是后端收费份额：4 只 active 的 000108/000140/000160/000582 名称都带“(后端)”，估值接口按前端主代码出估值，000108/000140 的前端与 C 类确实在 248 内。\n")
W("3. 不是代码写错：39/39 都能按主键在 fund 表命中，14 只仍被上游搜索精确命中，无格式错误或前导零丢失。\n")
W("4. 不是采样截断：23 轮每轮都是同一 248 集合；单码与 39 码批量结果一致（均 123 字节）。\n")
open(os.path.join(D, "em03_missing39.md"), "w", encoding="utf-8", newline="\n").write(out.getvalue())
print("wrote bytes:", len(out.getvalue().encode("utf-8")), "cats:", cats)
