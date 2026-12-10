# 免费基金 API 实测报告 v2（第二轮复核）

- 审计对象：`free_fund_api_audit_2026-12-08.md` 列出的 21 个端点 + 第一轮补充的 EM-02b、EM-03b
- 复核时间：2026-12-08 10:07 起（第二轮），实测集中在 10:12–11:00 交易时段
- 证据根目录：`audit/2026-12-api-audit/`（`pcap.jsonl`、`evidence/<eid>/*.body`、`samples_em03.jsonl`、`drafts/*.py`）
- 第一轮原始报告保留未改：`api_test_report.md`、`api_test_results.json`

## 0. 结论先行

1. **第一轮把 EID-01 判成 STALE 是错的**，根因是探测脚本把 `endDate` 写死成 `2026-12-04`（`drafts/probe.py:235-245`）。用真实窗口重测，EID 有 2026-12-07 的净值，且与项目库 `em_b1` 逐位一致。EID 应定位为**官方校验源**，不是过期源。
2. **第一轮把 EM-03 判成"活的盘中估值"也不成立**。23 轮采样（10:10–10:55，45 分钟、5,704 条样本、248 只基金，其中 30 只有 GSZ）显示 **GSZ 一次都没变过，只有 GZTIME 在推进**；`|GSZ-NAV|` 的 p90 只有 0.0003。对债券指数基金它是"昨日净值 + 万分之几偏移"，对主动债基覆盖率 **0/218**。
3. **计数口径**：第一轮"22 个接口"与总表 23 行都对，但说的不是一件事——**23 个测试单元 = 22 个逻辑接口 + 1 个备用域名（EM-03b）**，真正独立上游 **6 家**。
4. **免费 ≠ 可商用**：全部端点无 API Key、无鉴权、去掉 Referer 仍 200，但没有任何一家给出可核验的使用许可；许可状态一律 UNKNOWN。
5. 本轮最重的发现不在 API 侧，而在**项目自身的发布链路**：一次 daily 内部两处 freshness 计算口径不一致，导致 2026-12-04 之后**再没有成功发布过**（详见 `audit_findings.md` P0-01/P0-02）。

## 1. 判定口径（比第一轮更严）

| 状态 | 含义（本轮收紧后的定义） |
|---|---|
| PASS | 真实业务请求 ≥2 只基金 × ≥2 个日期，字段语义可解释，数值可跨源对齐 |
| LIMITED | 接口可用、数据真实，但**对当前项目的债基筛选业务没有可用信号**或覆盖率极低 |
| PARTIAL | 可用但存在结构/语义缺陷，需要专门分支才能安全接入 |
| BLOCKED | 上游业务下线或恒返回错误 |
| EMPTY | 端点存在但恒返回空壳 |
| UNVERIFIED | 因时段、权限、许可无法验证，明确标记而不是猜 |

第一轮的问题之一是"HTTP 200 即 PASS"的倾向。本轮对每个 PASS 都要求：**至少一只基金的数值能与第二个独立上游对上**，否则降为 PARTIAL/UNVERIFIED。

## 2. 端点判定总表（23 个测试单元 / 22 个逻辑接口）

| ID | 端点 | 上游 | 第一轮 | 第二轮 | 关键依据 |
|---|---|---|---|---|---|
| TX-01 | `qt.gtimg.cn/?q=jj{code}` | 腾讯 | PASS | PASS | 单码 89B，字段 `~净值~日期~涨跌幅` 稳定 |
| TX-02 | `qt.gtimg.cn/?q=jj{a},jj{b},...` | 腾讯 | PASS | PASS | 3 码 259B，线性扩展 |
| TX-03 | `stockjs.finance.qq.com/fundUnitNavAll/data/year_all/{code}.js` | 腾讯 | PASS | PASS | 年内全量 JS，110022 单文件 133,702B；**只回最近 2000 根** |
| TX-04 | `smartbox.gtimg.cn/s3/` | 腾讯 | PASS | PASS | 名称联想，与净值无关 |
| TX-05 | `web.ifzq.gtimg.cn/fund/newfund/fundSsgz/getSsgz` | 腾讯 | BLOCKED | BLOCKED（确认下线） | 24 次请求恒 47B，`{"code":21,"msg":"interface offline"}` |
| DJ-01 | `danjuanapp.com/djapi/fund/{code}` | 蛋卷 | PARTIAL | PARTIAL | 最新净值在 `fund_derived` 子对象，货币基金结构不同 |
| DJ-02 | `/djapi/fund/detail/{code}` | 蛋卷 | PASS | PASS | 档案/公司/持仓文本 |
| DJ-03 | `/djapi/fund/nav/history/{code}?page&size` | 蛋卷 | PASS | PASS | 分页历史，size=1000 可用（registry 已按 1000 配置） |
| DJ-04 | `/djapi/fund/growth/{code}?day=ty` | 蛋卷 | PASS | PASS | 收益曲线含基准/同类 |
| DJ-05 | `/djapi/fundx/base/fund/achievement/{code}` | 蛋卷 | PASS | PASS | 阶段业绩/回撤 |
| DJ-06 | `.../record/asset/percent` | 蛋卷 | PASS | PASS | 资产配置占比 |
| DJ-07 | `.../record/manager/list` | 蛋卷 | PASS | PASS | 经理列表 |
| DJ-08 | `/djapi/fund/order/v2/trade_date` | 蛋卷 | PASS | PASS | 申赎确认日 |
| DJ-09 | `/djapi/fund/derived/{code}` | 蛋卷 | PASS | PASS | 派生指标（区间收益/排名） |
| EID-01 | `eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do` | 证监会 | **STALE** | **PASS（官方校验源）** | 12-07 净值与 `em_b1` 完全一致；见 §3 |
| THS-01 | `fund.10jqka.com.cn/data/Net/info/...jsonp_g.html` | 同花顺 | PARTIAL | PARTIAL | 6.2MB JSONP 全市场，`date` 参数语义不一致，不能当指定日快照 |
| SN-01 | `vip.stock.finance.sina.com.cn/.../Market_Center.getHQNode` | 新浪 | PASS | PASS | 场内行情，含折溢价所需价格 |
| SN-02 | `finance.sina.com.cn/realstock/company/{sym}/hisdata_klc2/klc_kl.js` | 新浪 | PARTIAL | PARTIAL | 压缩 JS K 线，需专用解析 |
| EM-01 | `fund.eastmoney.com/pingzhongdata/{code}.js` | 东财 | PASS | PASS | 全量净值序列（572KB/只），项目已在用 |
| EM-02 | `fundf10.eastmoney.com/F10DataApi.aspx` | 东财 | EMPTY | EMPTY | 恒 `var apidata=` 空壳，12B |
| EM-02b | `api.fund.eastmoney.com/f10/lsjz` | 东财 | PASS | PASS（有限制） | pageSize 被**静默截断到 20**，见 §5 |
| EM-03 | `fundcomapi.tiantianfunds.com/mm/newCore/FundValuationLast` | 东财 | PARTIAL | **LIMITED** | 覆盖仅指数类，GSZ 静态，见 §4 |
| EM-03b | `fundcomapi.eastmoney.com/...`（备用域名） | 东财 | （未单列） | PASS（同源） | 与 EM-03 同 payload，**不算独立上游** |

统计：PASS 16 / LIMITED 1 / PARTIAL 3 / BLOCKED 1 / EMPTY 1 = 22 个逻辑接口；加 EM-03b 共 23 个测试单元。
独立上游：腾讯、蛋卷（雪球）、东财、证监会、同花顺、新浪 = **6 家**。

## 3. 重点复核 A：EID-01（推翻第一轮结论）

### 3.1 第一轮为什么错

`drafts/probe.py` 里 EID 的 `aoData` 把窗口写死：

```python
("startDate", "2026-12-01"), ("endDate", "2026-12-04")   # probe.py:235-245
```

12-08 探测、窗口止于 12-04，当然看不到 12-07 的数据。第一轮据此判"滞后一个交易日"，**证据不足**。

### 3.2 重测方法

窗口放到 `2026-11-20`–`2026-12-08`，10 只基金（含货币基金 000198、ETF 联接 000087/165809）× 3 组请求（wide=60 行、page1、page2），共 30 次请求，body 全部落盘 `evidence/EID-01/`。

### 3.3 三个结构陷阱（会让解析器静默拿到错值）

1. **`aaData` 是 dict 列表，不是数组列表**。第一轮 `analyze.py` 与我的第一版解析都按 `r[4]` 取值，直接 `parse_fail`。
2. **每个估值日成对出现两行**：`idStr` 相差 1，一行 `shareNetValue`/`totalNetValue` 全空，一行有值。000003 wide 返回 24 行 = 12 个估值日 × 2 行。**取 `aaData[0]` 必得空值**。
3. **短名是 GBK 字节**，按 utf-8 解是乱码；要 `gb18030`。货币基金 000198 的 `shareNetValue` 为空，收益在 `gainPer=0.2135`（万份收益口径）。

### 3.4 分页与覆盖

- `iDisplayLength=10` 时 `iTotalRecords` = 24（000003/000015/000074/000084/000606）或 12（000005）；page1 返回最新 10 行（含 12-07），page2 从第 10 行起返回到 11-30 及更早 → **分页真实有效，不是只给首页**。
- 000087 / 000400 / 000798 / 165809 恒 0 行（`iTotalRecords=0`）。查库：000087 `fund_status='liquidated'`（嘉实中证金边中期国债ETF联接）→ **接口只披露存续基金**，清盘基金天然为空，不能算故障。

### 3.5 数值对齐（决定性证据）

2026-12-07 单位净值 / 累计净值，EID 与项目库 `nav_source='em_b1'`：

| 基金 | EID | 项目库 em_b1 | 一致 |
|---|---|---|---|
| 000003 | 0.908 / 1.118 | 0.908 / 1.118 | ✓ |
| 000005 | 1.0279 / 1.5678 | 1.0279 / 1.5678 | ✓ |
| 000015 | 1.2137 / 1.6043 | 1.2137 / 1.6043 | ✓ |
| 000074 | 1.894 / 1.894 | 1.894 / 1.894 | ✓ |
| 000084 | 1.2624 / 1.5004 | 1.2624 / 1.5004 | ✓ |
| 000606 | 1.0811 / 1.3856 | 1.0811 / 1.3856 | ✓ |

12-04、12-03 同样逐日对齐。

### 3.6 定位

- **可作官方校验源**：T+1 早间即可取到前一交易日，比商业源更权威，适合做 `nav_cross_check` 的第三方裁判。
- **不适合做唯一主源**：①只披露存续基金，清盘/合并基金历史取不到；②无 `growth_pct` 字段，涨跌幅要自己按前值算（遇分红拆分需复权，风险高）；③单次 10 行分页、全市场要按基金逐只拉，成本高于 `em_pzd` 批量。
- 建议：**第三源（校验）**，只在 `require_cross_check` 的 mismatch 复核路径上按需调用，不进日常批量采集。

## 4. 重点复核 B：EM-03（第一轮最重要的发现，也是最重要的误判）

端点：`https://fundcomapi.tiantianfunds.com/mm/newCore/FundValuationLast`

### 4.1 真实性：GSZ 没有在动

采样：`drafts/probe_r2.py loop 45 120` → 每 2 分钟一批，248 只基金分 2 个请求（178 + 70 行），共 **23 轮**（10:10–10:55，交易时段），落 `samples_em03.jsonl`（**5,704 行**）。

| 指标 | 结果 |
|---|---|
| 有 GSZ 的基金 | 30 只（全部为指数型-固收） |
| GSZ 采样数 | **690** |
| **GSZ 在 23 轮里发生过变化的基金** | **0 / 30** |
| 每轮都在推进的字段 | 只有 `GZTIME`（23 个不同值，10:10→10:55） |
| `abs(GSZ - NAV)` | p50 0.000000，p90 0.000300，p99 0.000300，max 0.000300 |
| `abs(GSZZL)` | p50 0，p90 0.0274%，max 0.0277% |
| 非零 GSZZL 样本 | **92 / 690**（取值仅 0.0192 / 0.0274 / 0.0277 三种） |

结论：**"GZTIME 在推进"不能证明估值在更新**。第一轮据此认为拿到了实时估值，是把时间戳当成了数据。对债券指数基金，这个字段实质是"上一交易日净值 + 万分之几的固定偏移"，日内不携带任何新信息。

### 4.2 覆盖率（按项目真实 `fund.type_text`，不用名字猜）

| 类型 | 基金数 | 返回行 | 有 GSZ | 覆盖率 |
|---|---|---|---|---|
| 指数型-固收 | 40（存续） | 30 | 30 | **100%** |
| 中短债 | 38 | 38 | 0 | 0% |
| 信用债 | 34 | 34 | 0 | 0% |
| 利率债 | 40 | 40 | 0 | 0% |
| 混合一级 | 40 | 40 | 0 | 0% |
| 混合二级 | 34 | 34 | 0 | 0% |
| 长债 | 32 | 32 | 0 | 0% |
| **主动债基合计** | **218** | 218 | **0** | **0%** |

- 缺失的 10 只指数型代码全部 `fund_status='liquidated'`（000087/003083/003085/003814/003817/003932/003934/003995/004085/005581）→ 接口按存续状态省略，**不是批量截断**。
- 批量语义：287 只分 2 个请求（200 + 87，URL 1,522B / 731B），返回 178 + 70 = 248 行；逐只单独请求缺失代码同样 0 行，证明"缺失"是业务决定而非分片丢失。

### 4.3 成本

- 200 码/请求可行（1,522B URL），287 只 2 个请求、约 290ms/请求。
- 项目全池 8,754 只 → 约 44 个请求/轮；若每 5 分钟一轮、每天 4 小时，约 2,100 请求/日。上游限流未测出（未触发 429），**属未验证项**。
- 但按 §4.1，主动债基拿不到值、指数类拿到的是静态值 → **这个成本换不来任何决策信息**。

### 4.4 判定

`LIMITED`：技术上可接、数据真实、成本可控，但**对当前"主动债基筛选"业务价值为零**，且"盘中估值"名不副实。若未来要做指数类展示，必须先解决 §4.1 的静态问题（例如用当日指数涨跌幅 + 持仓久期自行推算，而不是信这个字段）。

## 5. 重点复核 C：EM-02b（项目在用接口的隐藏限制）

| 参数 | 实测 |
|---|---|
| `pageSize=20` | 20 行，4,474B |
| `pageSize=50/100/200` | **仍然 20 行、4,474B** → 参数被静默截断，不报错 |
| `pageIndex=1/2` | 12-07→11-10 / 11-09→10-13，无重叠 |
| `pageIndex=100`（ps=20） | 正常返回 2018-10-17 起的 20 行 |
| `pageIndex=200/300` | 0 行（184B）→ 深度上限约 2,000–4,000 条 |
| `startDate/endDate` | 生效：11-20–12-08 返回 12 行 |
| `TotalCount` | 字段缺失（None）→ 无法预知页数，只能翻到空 |
| 货币基金 000198 | `DWJZ=0.2189`（万份收益）、`LJJZ=0.7760`（七日年化）、`JZZZL=0.00` |

两个坑：

1. **`pageSize` 静默截断**：任何"一次拉 500 条"的回补代码都会拿到 20 条却不报错，表现为"回补成功但数据缺"。回补必须按**日期窗**切片（每窗 ≤ 20×页数），不能靠调大 pageSize。
2. **货币基金字段语义冲突**：同样叫 `DWJZ`，货基是万份收益、债基是单位净值。项目 `_parse_lsjz`（`fundana/validate/cross.py:230`）直接当净值用；当前宇宙只有债基所以没炸，一旦扩池就是**把 0.2189 写成单位净值**的静默污染。

项目现状：`config/source_registry.yaml:93` 固定 `pageSize=20`，`em_lsjz` 仅作 `dj_nav` 的 403 降级校验源、从不写入 `fund_nav_daily` → 今天没有实际损害，但限制必须写进文档。

## 6. 免费性、鉴权、许可（三个不同概念）

| 维度 | 实测结论 |
|---|---|
| 需要 API Key | 否（22 个逻辑接口全部无 key） |
| 需要登录/Cookie | 否 |
| 需要 Referer/UA | 第一轮验证：去掉 Referer 仍 200；UA 用普通浏览器 UA |
| 频控 | 未触发 429/403；限流阈值未知（未验证项） |
| 使用许可 | **UNKNOWN**：6 家均无公开 API 条款页可核验；未做 robots/ToS 法律审查 |
| 商用/再分发 | **未获授权**，不得据此宣称"免费可商用" |

因此本报告的"免费"只表示**当前匿名可访问、无计费**，不等于许可允许长期/商用/再分发。正式产品化前，需要法务对东财/蛋卷/腾讯/同花顺/新浪逐家确认；证监会 EID 属政府公开披露，风险最低。

## 7. 证据索引

| 内容 | 路径 |
|---|---|
| 第一轮请求流水（124 条，23 个 endpoint_id） | `audit/2026-12-api-audit/pcap.jsonl` |
| 第一轮原始响应 | `audit/2026-12-api-audit/evidence/<EID>/*.body` |
| EID 重测脚本/响应 | `drafts/probe_eid_r2.py`、`evidence/EID-01/*` |
| EM-03 采样器/样本 | `drafts/probe_r2.py`、`samples_em03.jsonl`（5,704 行） |
| EM-03 分析 | `drafts/em03_delta.py` |
| EM-02b 限制测试 | `drafts/em02b_r2.py`、`drafts/em02b_limits.py`、`evidence/EM-02b/*` |
| 数据库取证脚本 | `drafts/db_probe1..7.py`、`db_holdings*.py`、`db_metric*.py`、`db_newfunds.py` |
| 调度器日志 | `drafts/sched.log`（1,544 行） |

## 8. 未完成验证项（不伪造结论）

| 项 | 状态 | 原因 |
|---|---|---|
| EM-03 盘后/非交易日行为 | UNVERIFIED | 采样窗口仅覆盖 10:1x–10:5x 交易时段 |
| EM-03 限流阈值 | UNVERIFIED | 未触发限流，未做压力测试 |
| EID 是否含 `growth_pct` | UNVERIFIED | 返回字段只有 `shareNetValue`/`totalNetValue`/`gainPer`，涨跌幅需自算 |
| 各家使用许可 | UNKNOWN | 无法从公开页面取得可核验条款 |
| TX-03 2000 根上限的替代 | UNVERIFIED | 腾讯只回最近 2000 根，长历史仍依赖东财 |
| THS-01 `date` 语义 | UNVERIFIED | 参数行为不一致，未穷举 |

---

**本报告只做实测与判定，不包含接入方案。** 接入建议见 `integration_audit_v2.md`，问题清单见 `audit_findings.md`，实施任务见 `implementation_plan.md`。
