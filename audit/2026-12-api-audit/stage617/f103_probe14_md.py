# -*- coding: utf-8 -*-
"""F-103 探针 14：由已取证的 JSON 生成中文报告 f103_obligation.md（只读、不连库）。"""
import json, os
from collections import Counter

BASE = os.path.dirname(os.path.abspath(__file__))
D = json.load(open(os.path.join(BASE, "f103_obligation.json"), encoding="utf-8"))
P = json.load(open(os.path.join(BASE, "f103_pool_stats.json"), encoding="utf-8"))

M = D["meta"]; S = D["sets"]; SC = D["scenarios"]; V = D["verifiability"]
F251 = D["funds_251"]; F24 = sorted(D["future_24"], key=lambda r: (r["estab_date"] or "9999", r["fcode"])); PRIO = D["priority"]
BD = M["business_date"]
L = []
w = L.append

def tbl(head, rows):
    w("| " + " | ".join(head) + " |")
    w("|" + "|".join(["---"] * len(head)) + "|")
    for r in rows:
        w("| " + " | ".join("" if c is None else str(c) for c in r) + " |")
    w("")

def n(x):
    return "null" if x is None else str(x)

def vlab(r):
    return {"verified": "verified", "vendor_declared": "vendor", "unverifiable": "**none**"}[r["verifiable"]]

def duedisp(r):
    return "未到期（estab 未到）" if r["set"] == "24" else n(r["due_after"])

w("# F-103 真实披露义务核验 · Stage 6.17")
w("")
w("> **只读取证**：业务日 %s，镜像 %s，库 `file:/app/var/db/fundana.db?mode=ro`（`uri=True`），"
  "全部脚本以 `docker exec -i fundana-api python -` 方式执行；未写入、未迁移、未 `--force`、未部署。" % (BD, M["image"]))
w("> **三态标注**：本报告全部数字属于「生产生效口径的只读复算」——既非代码实现声明，也非隔离验证结论。")
w("> **数据纪律**：所有数字来自实际查询（SQL 见 §2.2）；取不到的写 `null` 并在 §8 说明原因，不做推断填充。")
w("> **口径警示**：「渠道无净值序列」不等于基金终止或未成立，本报告不把它当终止证据；宽限期一律取 "
  "`first_seen + 31`，不自行放宽（依据 `coverage_policy.py:564-573`，`new_fund_days=30` 加 1 天边界）。")
w("")

w("## 0 结论速览")
w("")
w("1. **集合来源全部落到代码与 SQL**：251 只 = `grace_new_fund` 191 + `unknown_lifecycle` 60，"
  "由 `universe.py:176-179` 与 `:174` 产生，且都被 `navcadence.py` 判为 `lifecycle_pending`；"
  "24 只未来成立日由 `universe.py:162-165` 单独判为 `estab_future_unverified`。")
w("2. **交集为 0**：251∩24 = 0，并集 275。两者互斥——251 只的成立日全部 ≤ 业务日（或缺失），"
  "24 只全部 > 业务日，`estab > business_date` 与 `estab <= business_date` 天然不重叠。")
w("3. **可核实性是本次最硬的缺口**：275 只里 `verified=0`。251 只中 191 只仅有供应商快照（jbgk 页面）作为成立日来源，"
  "60 只任何来源都没有成立日；24 只全部只有 jbgk 占位页。")
w("4. **24 只没有一条公告证据**：`raw_object` 全库公告类 URL 计数为 0；24 只每只仅 2 个对象"
  "（`pingzhongdata/*.js` + `jbgk_*.html`），jbgk 页面「基金经理 / 净资产规模」全部是 `---` 占位符——这不是成立证据，是档案缺项。")
w("5. **压力测试全部不达标**（固定条件压力，非预测）：(a) 251 全入到期 96.1739%、差 72；"
  "(b) 251∩未验证入到期同为 96.1739%、差 72（因 `verified=0`，两口径退化为同一式）；"
  "(c) 24 回 full 95.4930%、差 132。基准到期口径 99.0566%（余量 172）。")
w("6. **宽限期不是「未成立」的挡箭牌**：191 只宽限内基金中有 **190 只存在同族份额在 %s 正常披露净值**——"
  "它们是有净值产品的增设份额，而非尚未运作的新基金。把「渠道无序列」当豁免，会漏掉这批真实的披露义务。" % BD)
w("7. **口径差异必须写清**：冻结发布 gen102 的分母是 8718（`coverage_pct=95.7559`），"
  "1.0.28 现行代码把 24 只未来成立日由 `monitor` 改判 `unknown` 后分母变 8742；到期分母 8374 两口径一致。")
w("")

w("## 1 取证环境与只读边界")
w("")
tbl(["项", "值"], [
    ["业务日 / as_of", BD],
    ["容器镜像", M["image"]],
    ["容器", "fundana-api（只读挂载 `fundana-var:/app/var`）、fundana-scheduler"],
    ["数据库 URI", "`" + M["db_uri"] + "`"],
    ["SQLite", M["sqlite"]],
    ["执行方式", "`docker exec -e PYTHONIOENCODING=utf-8 -i fundana-api python - < f103_probe*.py`"],
    ["宿主解释器", "`.venv/Scripts/python.exe`（仅用于离线生成报告，不连库）"],
    ["写入操作", "无。未 `--force`、未 migrate、未写 `fundana-var`"],
    ["三态", M["three_state"]],
])
w("只读边界的三条自证：①连接串带 `mode=ro`，写语句会被 SQLite 拒绝；②所有探针只做 `SELECT` / `PRAGMA`；"
  "③报告生成器只读本目录 JSON，不触碰容器与卷。")
w("")

w("## 2 集合来源：表 / 列 / SQL / 判定口径")
w("")
w("### 2.1 使用的表与关键列")
w("")
tbl(["表", "关键列", "用途"], [
    ["`fund`", "fcode, name, type_text, fund_status, estab_date, estab_source, estab_verified_at, first_seen_date, last_seen_date", "成立日、来源、核验标记、首见日"],
    ["`fund_nav_daily`", "fcode, nav_date, unit_nav, acc_nav, growth_pct, nav_source, raw_sha256, date_evidence", "净值序列存在性、当日覆盖"],
    ["`fund_lifecycle`", "fcode, status, effective_date, reason, source, raw_json", "清算/终止（445 只有记录，本集合无）"],
    ["`fund_lifecycle_state`", "fcode, lifecycle_state, disclosure_state, availability_state, estab_date, first_nav_date, last_nav_date, evidence", "生命周期判定落盘"],
    ["`src_jbgk_profile`", "code, business_date, observed_at, estab_date, asset_scale, share_scale, raw_sha256", "供应商档案快照（成立日来源之一）"],
    ["`raw_object`", "sha256, url, http_status, fetched_at, bytes_gz, content_type", "原始证据可回溯性、公告存在性"],
    ["`universe_scope_v2`", "context_id, fcode, included, reason, pool, estab_date, first_nav_date, last_nav_date, nav_on_date", "冻结 context 的池子归属"],
    ["`publication`", "publication_id, generation, nav_as_of, coverage_pct, coverage_basis", "冻结发布基线"],
])
w("### 2.2 SQL 原文（逐条，实际执行）")
w("")
for k, v in D["sources"]["sql"].items():
    w("**%s**" % k)
    w("")
    w("~~~sql")
    w(v.strip())
    w("~~~")
    w("")
w("### 2.3 判定口径（代码位置）")
w("")
tbl(["口径", "代码位置", "规则"], [
    ["池子分类", "`fundana/universe.py:136-188`", "按 fund_status / estab / 净值存在性 / 宽限期分池"],
    ["成立日是否已核验", "`fundana/universe.py:123-133`", "`estab_verified_at` 非空 或 `estab_source` 前缀 ∈ {official, announcement, verified}"],
    ["未来成立日", "`fundana/universe.py:162-165`", "`estab > business_date` 且未核验 → `pool=unknown` / `reason=estab_future_unverified`"],
    ["成立日缺失", "`fundana/universe.py:174`", "`estab` 为空且无净值 → `unknown_lifecycle`"],
    ["宽限期", "`fundana/universe.py:176-179`", "`business_date - estab <= grace_days(90)` → `grace_new_fund` / `pool=pending`"],
    ["披露节奏", "`fundana/navcadence.py:101-202`", "`n<5` 且 estab 在 90 天内 → `lifecycle_pending/within_grace`；否则 `first_seen<=30` → `lifecycle_pending/newly_discovered`"],
    ["到期判定", "`fundana/coverage_policy.py:253-310`", "`due = in_pool and _is_due(cls, basis)`；`lifecycle_pending` 不计入"],
    ["覆盖率口径", "`fundana/coverage_policy.py:468-648`", "`DUE_MIN=0.97`、`FULL_MIN=0.88`；分子要求 `nav_on_date` 且 `evidence_kind != unproven`"],
    ["宽限到期日", "`fundana/coverage_policy.py:564-573`", "`first_seen + new_fund_days + 1`（= first_seen+31）"],
])
w("### 2.4 池子构成（业务日实测）")
w("")
tbl(["维度", "构成"], [
    ["monitor", P["monitor_size"]],
    ["should_disclose（full 分母）", P["should_disclose_size"]],
    ["due（到期分母）", P["due_universe_size"]],
    ["by_pool", json.dumps(P["by_pool"], ensure_ascii=False)],
    ["by_reason", json.dumps(P["by_reason"], ensure_ascii=False)],
    ["by_class", json.dumps(P["by_class"], ensure_ascii=False)],
    ["due_basis_mix", json.dumps(P["due_basis_mix"], ensure_ascii=False)],
    ["evidence_mix", json.dumps(P["evidence_mix"], ensure_ascii=False)],
])
w("")

w("## 3 251 与 24 的集合关系")
w("")
tbl(["集合", "定义", "大小"], [
    ["251（宽限 / 新发现未到期）", "`pool_reason ∈ {grace_new_fund, unknown_lifecycle}` 且 `schedule_class=lifecycle_pending` 且 `due=false`", S["noseries_251"]],
    ["24（未来成立日）", "`estab_date > %s` 且未核验" % BD, S["future_24"]],
    ["交集", "两者共有", S["intersection"]],
    ["并集", "两者合并", S["union"]],
    ["池内 no_series（含已到期 47 只）", "obs=0 且 `last_nav_date` 为空", S["noseries_in_pool"]],
    ["其中已进到期分母", "`no_nav_never` 39 + `unknown_lifecycle+unknown_schedule` 8", S["noseries_already_due"]],
])
w("**差额**：并集 275 − 交集 0 = 275；池内 no_series 322 − 并集 275 = 47（已到期但当天无净值的部分，已计入分母）。")
w("")
w("不重叠的原因是判定条件互斥：24 只满足 `estab > business_date`，251 只满足 `estab <= business_date` 或 `estab IS NULL`。"
  "SQL 交叉验证（`f103_probe6_main.py` 的 intersection 查询）返回 0 行。")
w("")
w("分池拆解：")
w("")
tbl(["pool|reason|class", "只数", "落在 251", "落在 24"],
    [[b["key"], b["n"], b["in_251"], b["in_24"]] for b in S["breakdown"]])
w("")

w("## 4 251 只：字段、聚合与逐只")
w("")
w("### 4.1 字段口径")
w("")
tbl(["字段", "来源", "口径说明"], [
    ["fcode / name / type_text", "`fund`", "基金代码、全称、类型文本"],
    ["estab_date", "`fund.estab_date`", "成立日；本集合 60 只为 `null`"],
    ["estab_source", "`fund.estab_source`", "来源标记；本集合全部 `null`（无官方标记）"],
    ["estab_verified_at", "`fund.estab_verified_at`", "官方核验时间；全库非空数为 **0**"],
    ["jbgk_estab", "`src_jbgk_profile.estab_date`（页面解析）", "供应商档案里的成立日；`---` 表示页面本身是占位"],
    ["first_seen_date", "`fund.first_seen_date`", "首次入库日，宽限起算点"],
    ["coverage_missing_type", "`fund_lifecycle_state.availability_state`", "缺失类型（如 `NO_VENDOR_NAV_SERIES`）"],
    ["due_after", "`coverage_policy.py:564-573` 计算", "宽限到期日 = first_seen+31"],
    ["分类", "`universe` + `navcadence`", "`grace_new_fund` / `unknown_lifecycle` / `estab_future_unverified` / `no_nav_never` 等"],
    ["可核实状态", "本报告判定（见下）", "`verified` / `vendor_declared` / `unverifiable` + 原因码"],
])
w("可核实状态的判定规则（本报告显式定义，避免含糊）：")
w("")
w("- `verified`：`estab_verified_at` 非空，或 `estab_source` 命中官方前缀，或存在可回溯的官方公告 raw 对象（sha256 在盘）。")
w("- `vendor_declared`：仅由供应商档案（jbgk / 东财页面等）给出成立日，无官方核验。")
w("- `unverifiable`：所有来源都没有成立日（`fund.estab_date` 为 null 且 jbgk 页面为 `---` 或无页面）。")
w("")
w("### 4.2 聚合")
w("")
c_reason = Counter(r["pool_reason"] for r in F251)
c_estab = Counter(n(r["estab_date"]) for r in F251)
c_due = Counter(n(r["due_after"]) for r in F251)
c_type = Counter(r["type_text"] for r in F251)
c_first = Counter(n(r["first_seen_date"]) for r in F251)
tbl(["维度", "分布"], [
    ["pool_reason", json.dumps(dict(c_reason), ensure_ascii=False)],
    ["estab_date", json.dumps(dict(c_estab), ensure_ascii=False)],
    ["first_seen_date（前 8）", json.dumps(dict(c_first.most_common(8)), ensure_ascii=False)],
    ["due_after（前 8）", json.dumps(dict(c_due.most_common(8)), ensure_ascii=False)],
    ["type_text（前 8）", json.dumps(dict(c_type.most_common(8)), ensure_ascii=False)],
    ["nav_rows=0", sum(1 for r in F251 if r["nav_rows"] == 0)],
    ["fund_status=active", sum(1 for r in F251 if r["fund_status"] == "active")],
    ["lifecycle_state=UNKNOWN", sum(1 for r in F251 if r["lifecycle_state"] == "UNKNOWN")],
    ["schedule_class=lifecycle_pending", sum(1 for r in F251 if r["schedule_class"] == "lifecycle_pending")],
    ["due=false（未进到期分母）", sum(1 for r in F251 if not r["due"])],
    ["同族有净值（as_of 当日）", V["family_nav_available"]],
    ["estab 落在交易日", sum(1 for r in F251 if r["estab_is_trading_day"] is True)],
])
w("按 `pool_reason` 拆开看，两批基金性质不同：")
w("")
w("- `grace_new_fund`（191 只）：`estab` 在 90 天宽限内，**190 只存在同族份额在 %s 有净值** → 基金在运作，缺的是本份额的序列。" % BD)
w("- `unknown_lifecycle`（60 只）：`estab` 缺失，**仅 1 只有同族净值**，且 36 只连 jbgk 页面都是 `---` → 档案层面就没有成立信息。")
w("")
w("### 4.3 逐只（抽样 20 只，全量见附录 A）")
w("")
samp = F251[::12][:20]
tbl(["fcode", "名称", "estab", "jbgk", "first_seen", "到期日", "分类", "可核实", "同族净值"],
    [[r["fcode"], r["name"], n(r["estab_date"]), n(r["jbgk_estab"]), n(r["first_seen_date"]),
      n(r["due_after"]), r["pool_reason"], vlab(r),
      "%s/%s" % (n(r["family_nav_on_asof"]), n(r["family_size"]))] for r in samp])
w("")

w("## 5 24 只未来成立记录（逐只）")
w("")
w("交易日判定用仓库 `fundana.cn_calendar.is_trading_day`，**不自造节假日表**。关键限制：`cn_calendar` 只带 2025/2026 的 "
  "`HOLIDAYS`，2027 年无表 → 函数回退为「周一至周五即交易日」。因此 19 只 `2027-01-01` 的 `True` 是**回退值**，"
  "不能作为「元旦非交易日」的证据（真实情况 2027-01-01 是元旦，A 股休市）。逐只 `estab_calendar_note` 字段标了 "
  "`calendar_fallback_weekday_only`。")
w("")
tbl(["fcode", "名称", "成立日", "星期", "交易日(仓库)", "日历依据", "jbgk 成立日", "基金经理", "规模", "raw 对象", "公告 hash"],
    [[r["fcode"], r["name"], n(r["estab_date"]), n(r["estab_weekday"]),
      n(r["estab_is_trading_day"]), r["estab_calendar_note"], n(r["jbgk_estab"]),
      n(r["jbgk_manager"]), n(r["jbgk_scale"]), n(r["raw_objects"]),
      "有" if r["announcement_hash_present"] else "**无**"] for r in F24])
w("**公告核验结论**：24 只全部**无**任何官方公告 hash。`raw_object` 全库公告类 URL 计数为 0；`eid.csrc.gov.cn` 仅 40 个对象，"
  "且全部服务于 445 只清算基金的 `fund_lifecycle`，本集合无一条。每只的 2 个 raw 对象是 `pingzhongdata/<code>.js`（2026-12-10）"
  "与 `jbgk_<code>.html`（2026-12-11），48/48 在盘可回溯。")
w("")
n_fam = sum(1 for r in F24 if (r["family_nav_on_asof"] or 0) > 0)
w("**这批日期更像「份额生效日」而不是「基金成立日」**：24 只中有 **%d 只存在同族份额在 %s 正常披露净值**"
  "（例如 031279 同族 4/5 有净值）。同一基金不可能既成立于 2027 年、又在 2026-12-11 披露净值——"
  "所以这些日期指向的是新设份额的生效日，或被供应商写成了占位值。这直接影响判定：若确为份额生效日，"
  "该份额对应的基金早已运作，`estab_future_unverified` 的保守处理方向安全（不进到期分母），但理由写错了。" % (n_fam, BD))
w("")
w("jbgk 页面本身是**占位页**：基金经理 `---`、净资产规模 `---`、`src_jbgk_profile.asset_scale='---'`。"
  "也就是说，24 只的成立日来源与 251 只中的 191 只同源——都是供应商快照，且这批连经理与规模都没填。")
w("")

w("## 6 固定条件压力测试")
w("")
w("**这是固定条件压力，不是预测**：分子一律取冻结复算的当日覆盖数（8348 / 8295），不假设任何补数；"
  "分母只按「哪些集合转入到期义务」变化。需要数 = `ceil(分母 × 0.97)`。")
w("")
tbl(["口径", "分母", "分子", "覆盖率", "需覆盖", "距 97% 差额", "达标"],
    [[s["label"], s["den"], s["num"], "%.4f%%" % s["pct"], s["need"],
      ("缺 %d" % s["shortfall"]) if s["shortfall"] > 0 else ("余 %d" % -s["shortfall"]),
      "是" if s["passed"] else "**否**"] for s in SC])
w("注：(c) 的 97% 只是拿同一把尺子对照；full 线自身门禁是 88%。")
w("")
w("基准（当前生效口径）：到期 8295/%d = 99.0566%%，余量 172；full 8348/%d = 95.4930%%。" % (S["due_size"], S["pool_size"]))
w("")
w("冻结发布 gen102 记录的分母是 8718（`coverage_pct=95.7559`）。差异来源：1.0.28 现行代码把 24 只未来成立日"
  "由 `monitor` 改判为 `unknown` 并纳入 `should_disclose`（8718+24=8742）；到期分母 8374 两口径相同，"
  "所以压力 (a)(b) 不受该差异影响。")
w("")
w("三个口径的含义差别要看清：")
w("")
w("- (a) 是**最坏上界**：把 251 只全部视为负有当日披露义务，跌破 97%，差 72。")
w("- (b) 是**「已验证者才算豁免」**的中间口径。实测 251 只 `verified=0`，所以 (b) 与 (a) 完全相同——"
  "这不是巧合，而是说明当前没有任何一只可以用「已核验」换取豁免。")
w("- (c) 反过来问：若 24 只被官方证明是未来成立、应予剔除，full 也只到 95.4930%，仍差 132——"
  "**24 只不是 full 不达标的原因**，把它们清出去并不能让 full 达标。")
w("")

w("## 7 可核实性分布与优先推进清单")
w("")
w("### 7.1 分布")
w("")
tbl(["集合", "verified", "vendor_declared", "unverifiable", "合计"],
    [["251", V["set_251"]["verified"], V["set_251"]["vendor_declared"], V["set_251"]["unverifiable"], V["set_251"]["total"]],
     ["24", V["set_24"]["verified"], V["set_24"]["vendor_declared"], V["set_24"]["unverifiable"], V["set_24"]["total"]],
     ["**并集 275**", V["union_275"]["verified"], V["union_275"]["vendor_declared"], V["union_275"]["unverifiable"], V["union_275"]["total"]]])
w("原因码分布：251 → %s；24 → %s。"
  % (json.dumps(V["reasons_251"], ensure_ascii=False), json.dumps(V["reasons_24"], ensure_ascii=False)))
w("")
w("翻译成人话：**275 只里没有一只有官方来源**。215 只的成立日只有供应商页面支撑，60 只连供应商页面都是空的。"
  "即「有官方来源」= 0 只，「仅供应商」= 215 只，「完全无来源」= 60 只。")
w("")
w("### 7.2 优先推进清单（40 只，按优先级）")
w("")
w("排序规则：24 只未来成立记录优先（一次核验可决定 24 只去留）→ 宽限内且到期日最早的 → 其余宽限内 → 无成立日的。")
w("")
w("动作代号：**A1** 按代码在 CSRC EID 检索成立 / 份额生效公告；**A2** 核验份额增设公告与份额生效日；"
  "**A3** 用基金全称补档案（代码检索不到时）；**A4** 登记 `vendor_placeholder` 并保持保守计入；**A5** 用同族净值序列做旁证。")
w("")
tbl(["#", "fcode", "名称", "集合", "estab", "宽限到期日", "可核实", "同族净值", "动作"],
    [[i + 1, r["fcode"], r["name"], r["set"], n(r["estab_date"]), duedisp(r),
      vlab(r), r["family"],
      ",".join(r["action_codes"])] for i, r in enumerate(PRIO)])
w("### 7.3 每类所需证据")
w("")
tbl(["类别", "下一步具体动作", "所需证据类型", "判定标准"], [
    ["24 只未来成立日", "EID 检索《基金合同生效公告》/《份额发售公告》；检索不到则登记 `vendor_placeholder` 并保持 `unknown_lifecycle`",
     "CSRC EID 成立公告 PDF（sha256 落 `raw_object`）、基金合同生效公告、同族份额净值序列", "公告日期 = 库内 `estab_date` 且可回溯 sha256 → `verified`"],
    ["191 只宽限内（同族有净值）", "核验《增设份额公告》/ 招募说明书的份额生效日；确认本份额是否已开放申赎",
     "CSRC EID 份额增设公告、招募说明书（份额类别生效日）", "份额生效日 ≤ 业务日 → 应进到期义务，不能留在宽限"],
    ["60 只无成立日", "先用基金全称在 EID 检索补档案；补齐前保持 `unknown_lifecycle`（不进 grace）",
     "CSRC EID 成立公告 PDF、基金全称 / 管理人档案、招募说明书", "取到官方成立日 → 重算 `due_after`"],
])
w("")

w("## 8 局限与未取得项（null 的原因）")
w("")
tbl(["项", "状态", "原因"], [
    ["`fund.estab_verified_at` 非空数", "0", "全库无任何基金走过官方核验流程，`estab_source` 也全为空"],
    ["官方公告 raw 对象", "0", "`raw_object` 无公告类 URL；EID 抓取只覆盖清算公告（445 只）"],
    ["24 只成立日官方证据", "null", "raw 里 48/48 只有供应商页面，无公告 hash"],
    ["2027 年交易日判定", "回退值", "`cn_calendar` 仅 2025/2026 `HOLIDAYS`，2027 回退为工作日口径，不作证据"],
    ["60 只成立日", "null", "`fund.estab_date` 为空且 jbgk 页面为 `---` 或无页面，无任何来源"],
    ["raw 实物覆盖率", "4810/95873", "`raw_object` 有 95,873 行，磁盘仅 4,810 个 `.gz`，多数对象未保留（历史清理）"],
    ["24 只是否真实存在", "null", "仅能证明「供应商快照这么写」，不能证明基金已成立或已发行"],
])
w("**方法学声明**：本报告不把「渠道无序列」当终止证据，也不把 jbgk 占位页当成立证据；"
  "宽限一律 `first_seen+31`，未做任何自行放宽。三口径压力是固定条件推演，不构成对未来的预测。")
w("")

w("## 附录 A · 251 只全量明细")
w("")
tbl(["#", "fcode", "名称", "estab", "jbgk", "first_seen", "到期日", "分类", "可核实", "同族"],
    [[i + 1, r["fcode"], r["name"], n(r["estab_date"]), n(r["jbgk_estab"]), n(r["first_seen_date"]),
      n(r["due_after"]), r["pool_reason"], vlab(r),
      "%s/%s" % (n(r["family_nav_on_asof"]), n(r["family_size"]))] for i, r in enumerate(F251)])

w("## 附录 B · 探针脚本与产物")
w("")
tbl(["文件", "作用"], [
    ["`f103_probe0_schema.py`", "表清单与列定义"],
    ["`f103_probe1_pool.py`", "复现 universe / coverage 池子"],
    ["`f103_probe2_tables.py`", "关键表结构与行数"],
    ["`f103_probe3_raw.py`", "`raw_object` / 磁盘实物探查"],
    ["`f103_probe4_share.py`", "份额族（family）关系"],
    ["`f103_probe5_facts.py`", "纯 SQL 事实核对"],
    ["`f103_probe6_main.py`", "主取证 → `f103_raw.json`"],
    ["`f103_probe10_evidence.py` / `f103_probe11_all.py`", "逐只 raw 证据 → `f103_evidence_275.json`"],
    ["`f103_probe13_pool_stats.py`", "池子构成 → `f103_pool_stats.json`"],
    ["`f103_probe12_report.py`", "结构化交付 → `f103_obligation.json`"],
    ["`f103_probe14_md.py`", "本报告 → `f103_obligation.md`"],
])
w("产物：`f103_obligation.json`（结构化，含 251+24 逐只记录与 SQL 原文）、`f103_obligation.md`（本文件）；"
  "中间件 `f103_raw.json`、`f103_evidence_275.json`、`f103_pool_stats.json`。")

out = os.path.join(BASE, "f103_obligation.md")
open(out, "w", encoding="utf-8").write("\n".join(L) + "\n")
print("md ok", os.path.getsize(out), "lines", len(L))
