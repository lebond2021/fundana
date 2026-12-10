# 国内公募基金免费 API 可用性审计报告

- 审计对象：《国内公募基金免费 API 清单与接入审计任务书》列出的 21 个 endpoint（补充实测 1 个同族入口 EM-02b）
- 审计时间：2026-12-08 09:09–09:52 CST（09:19 盘前、09:30:4x / 09:47-09:49 开盘后两次、09:42 / 09:51 覆盖率抽样，共 5 轮估值采样）
- 执行环境：Windows 11 / Python 3.12.10 / requests；家宽出口，无代理、无 cookie 复用
- 机器可读结果：audit/2026-12-api-audit/api_test_results.json；原始证据：audit/2026-12-api-audit/evidence/<endpoint_id>/*.body；请求流水：audit/2026-12-api-audit/pcap.jsonl
- 判定全部基于真实响应报文，无一条来自文档或二手资料；失败项保留原始 body，不删除、不补写

---

## 0. 摘要

| 指标 | 值 |
| --- | --- |
| 实测 endpoint | 22（文档 21 + 补充入口 EM-02b） |
| PASS | 15 |
| PARTIAL | 4（DJ-01、THS-01、SN-02、EM-03） |
| STALE | 1（EID-01） |
| BLOCKED | 1（TX-05） |
| EMPTY | 1（EM-02） |
| 无需鉴权即可访问 | 22 / 22（去掉 Referer 与 X-Requested-With 后仍 200） |
| 净值跨源不一致数 | 0（14 组配对，unit_nav_spread 全为 0） |
| 盘中估值可用范围 | 指数/ETF/联接类 82%（70/85 有 GSZ）；主动基金 1.8%（2/114） |
| 请求总量 | 124 次，0 次 HTTP 错误 |

**四条硬结论：**

1. **盘中实时估值不是"不存在"，而是"只对指数/ETF/联接类存在"。** 腾讯 TX-05 已业务下线（{"code":21,"msg":"interface offline","data":[]}，24 次采样恒 47B，盘前与开盘后一致）。东财 EM-03 **是活的盘中估值**：09:19 盘前采样 GZTIME 仍为 2026-12-07 15:00，09:30:4x 采样已推进到 09:27/09:28，09:47-09:49 采样推进到 09:47/09:48 —— 逐基金错峰、滞后墙钟约 2 分钟。但覆盖是分层的：THS 债券型 200 只抽样里，名称含 指数/ETF/联接/LOF 的 85 只中 70 只有 GSZ（82%），其余主动型 114 只中只有 2 只（1.8%）；74 只混合样本 40 只有值（54%）。**对以主动债基为主的筛选场景，等于没有盘中估值；债券指数基金能拿到。**
2. **正式净值侧供给充足且高度一致。** 腾讯 TX-01/TX-03、蛋卷 DJ-01/DJ-03/DJ-09、东财 EM-01/EM-02b 对同一 (code, nav_date) 的单位净值完全一致（14 组配对零分歧），可互为容灾。
3. **官方披露 EID-01 有真实滞后**：同一时点官方只到 2026-12-04，商业源已到 2026-12-07，差一个交易日 → 只能做事后官方背书，不能做主源。
4. **同源重复必须去重**：TX-01/TX-02 同一后端；EM-03/EM-03b 同 payload；EM-01 与 EM-02b 是同一净值事实的两个入口；DJ-01/DJ-03/DJ-04/DJ-09 是同一家不同视图。真正独立的上游只有 4 家：腾讯、雪球蛋卷、东财、证监会，另加同花顺与新浪两个场内源。

---

## 1. 方法与可复核性

- 探针：audit/2026-12-api-audit/probe.py（会话复用、UA 固定 Chrome 131、单进程顺序请求）
- 频控：同 host 最小间隔 2.0s；eid.csrc.gov.cn 6.0s（满足文档 ≥6s 翻页要求）
- 不落 Cookie、不带登录态；仅带各站常规 Referer 与 X-Requested-With，并额外跑一轮 noref（去掉 Referer）复验鉴权/防盗链
- 响应留存：原始字节写 evidence/<endpoint_id>/<tag>_<sample>_<HHMMSS>.body，8MB 上限（EM-01 572KB、THS-01 6.2MB 均完整）
- 归约：analyze.py 重新解析留存 body 生成 api_test_results.json（不重新联网，结果可复现）
- 样本矩阵：110022 000001 005827 161725 001632 510300 159915 000198 040046 999999（主动股票、混合、指数/LOF、ETF、货基、QDII、不存在代码）
- 历史窗口：2026-12-01 ~ 2026-12-04，另加各接口默认最新
- 交易时段判定按 pcap.jsonl 的 ts_cn 计算，不按标签自证

复核命令（在仓库根 C:/Users/nick/Documents/fund/fund）：

~~~bash
.venv/Scripts/python.exe audit/2026-12-api-audit/probe.py summary      # 查看已有流水
.venv/Scripts/python.exe audit/2026-12-api-audit/probe.py baseline     # 重新打一轮基线
.venv/Scripts/python.exe audit/2026-12-api-audit/probe.py estimate T2  # 盘中第二轮采样
.venv/Scripts/python.exe audit/2026-12-api-audit/analyze.py            # 重新生成 api_test_results.json
~~~

---

## 2. 逐接口实测结果

### 2.1 总表

| ID | 上游 | 结论 | 请求数 | HTTP | 中位时延 | 中位体积 | 关键事实 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| TX-01 | 腾讯 | PASS | 11 | 200 | 38ms | 89B | 单只实时净值 v_jj{code} |
| TX-02 | 腾讯 | PASS | 1 | 200 | 37ms | 259B | 批量同构，q= 多值 |
| TX-03 | 腾讯 | PASS | 7 | 200/404 | 107ms | 110KB | 全历史三列，无日增长率 |
| TX-04 | 腾讯 | PASS | 3 | 200 | 330ms | 88B | 代码/名称/拼音检索 |
| TX-05 | 腾讯 | **BLOCKED** | 24 | 200 | 73ms | **47B** | 估值接口业务下线 code 21 |
| DJ-01 | 蛋卷 | PARTIAL | 4 | 200 | 437ms | 7.7KB | 档案；货基返回 600001 |
| DJ-02 | 蛋卷 | PASS | 1 | 200 | 124ms | 10.3KB | 公司/资产配置（GBK） |
| DJ-03 | 蛋卷 | PASS | 2 | 200 | 97ms | 742B | 净值历史分页 |
| DJ-04 | 蛋卷 | PASS | 1 | 200 | 142ms | 34KB | 复权收益曲线 |
| DJ-05 | 蛋卷 | PASS | 1 | 200 | 101ms | 4.2KB | 年度业绩/回撤 |
| DJ-06 | 蛋卷 | PASS | 1 | 200 | 99ms | 4.6KB | 资产比例快照 |
| DJ-07 | 蛋卷 | PASS | 1 | 200 | 103ms | 298B | 经理列表 |
| DJ-08 | 蛋卷 | PASS | 1 | 200 | 204ms | 299B | 交易确认日 |
| DJ-09 | 蛋卷 | PASS | 1 | 200 | 97ms | 2.1KB | 派生净值+区间收益 |
| EID-01 | 证监会 | **STALE** | 5 | 200 | 143ms | 6.5KB | 官方披露，滞后 1 交易日 |
| THS-01 | 同花顺 | PARTIAL | 9 | 200 | 1304ms | **6.2MB** | 分类批量，date 语义不一致 |
| SN-01 | 新浪 | PASS | 4 | 200 | 458ms | 32KB | 场内行情，非净值 |
| SN-02 | 新浪 | PARTIAL | 2 | 200 | 291ms | 51KB | KLC 压缩字面量，未解码 |
| EM-01 | 东财 | PASS | 5 | 200 | 185ms | 471KB | pingzhongdata 全历史 |
| EM-02 | 东财 | **EMPTY** | 6 | 200 | 68ms | **12B** | F10DataApi 空载荷 |
| EM-02b | 东财 | PASS | 1 | 200 | 567ms | 4.5KB | lsjz 同事实可用入口 |
| EM-03 | 东财 | PARTIAL | 29 | 200 | 24ms | 271B | 盘中估值可用，指数类 82% / 主动基金 1.8% |
| EM-03b | 东财 | PASS | 3 | 200 | 474ms | 1.2KB | 备用域同 payload |

### 2.2 腾讯（TX）

**TX-01** qt.gtimg.cn/q=jj{code}

- 响应（GBK）：v_jj110022="110022~易方达消费行业股票A~0.0000~0.0000~~3.0980~3.0980~2.9236~2026-12-07~";
- 字段位：[5]=unit_nav 3.0980、[6]=acc_nav 3.0980、[7]=growth_pct 2.9236（百分点）、[8]=nav_date 2026-12-07
- 8 个有效样本全部是 2026-12-07 的净值；999999 返回 v_pv_none_match="1";（21B）→ 不存在代码行为确定
- 第 3/4 字段恒为 0.0000（原估值位，已停更）→ 不能当估值用

**TX-02** 同后端批量，q=jj110022,jj000001,jj161725 → 3 条 v_jj 记录，字段与单只完全一致。

**TX-03** web.ifzq.gtimg.cn/appstock/app/fundNavAllYearData?code=jj{code}

- 结构：{"code":"jj110022","data":[["20100827","1.0010","1.0010"],...],"name":"..."}
- 110022 3929 行（2010-08-27 → 2026-12-07）；161725 2801 行（2015-05-29 → 2026-12-07，acc 2.3466）；040046 3226 行末 2026-12-04（QDII 滞后 2 个交易日）；000198 货基 data 为空数组；999999 → nginx 404
- 只有三列（日期/单位/累计），没有日增长率，需自行计算；早期为周频（110022 首两行间隔 7 天）→ 不能假定连续日频

**TX-04** smartbox.gtimg.cn/s3/?t=all&q={kw} → v_hint="jj~110022~易方达消费行业股票A~yfdxfhygpa~KJ^..."，记录用 ^、字段用 ~，名称为 \uXXXX 转义；前缀混 jj/sz/sh（161725 返回 sz|LOF）。

**TX-05** 估值：全部 8 样本、24 次请求（含开盘后两轮），body 恒为 47B：

~~~json
{"code":21,"msg":"interface offline","data":[]}
~~~

盘前（09:19）与开盘后（09:30:41 起）采样一致 → 业务下线，不是网络/鉴权/参数问题。

### 2.3 雪球蛋卷（DJ）

- danjuanapp.com 会 301 跳到 danjuanfunds.com（已跟随，final_url 有记录）
- **DJ-01** 档案：110022/161725 返回 fund_derived.unit_nav=3.0980 / nav_grtd=2.9236 / end_date=2026-12-07；000198 返回 {"result_code":600001,"message":"用户数据不存在"} → 货基不在覆盖范围，解析必须按 result_code 判失败
- **DJ-02** 公司+持仓文本 10.3KB，GBK 编码（按 UTF-8 解会乱码）
- **DJ-03** items[{date,nav,percentage,value}]，最新 2026-12-07 nav=3.0980 percentage=2.92
- **DJ-04** data.fund_nav_growth[]{date,nav,percentage,value,than_value,performance_value} 34KB → 复权收益曲线，不是单位净值序列
- **DJ-05** annual_performance_list：中文 period_time，含自身/基准净值与最大回撤
- **DJ-06** data.source=2026-09-30（季报口径），股票 90.45% / 现金 6.59% / 债券 2.04%，含 stock_list 明细
- **DJ-07** 经理列表：name/work_year/post_date/cp_term/cp_rate/post_name/performance_year/fund_total_nav
- **DJ-08** 交易规则：buy_query_date=12-10、buy_confirm_date=12-09、sale_confirm_date=12-09、sale_query_date="12-11 12:00前"
- **DJ-09** 派生：fd_code,end_date=2026-12-07,unit_nav=3.0980,unit_acc_nav=3.0980,nav_grtd=2.9236,nav_grl1w…nav_grbase=209.8,srank_l1m=78/1148 → 净值与区间收益混在同一响应，必须分开落库

### 2.4 证监会电子披露（EID-01）

- 端点：eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do，aoData 为 JSON 数组序列化
- 宽窗口（2026-11-01~12-04，iDisplayLength=30）：200 / 40219B / iTotalRecords=25，25 行，valuationDate 2026-11-02…2026-12-04，shareNetValue=3.010(12-04)、2.974(12-03)
- 窄窗口（12-01~12-04）：只有 7 行；第 2 页 {"iTotalRecords":0,"aaData":[]} → 分页行为正常（iDisplayStart=10 无数据只因窗口内数据不足）
- 字段：code/shortName/valuationDate/shareNetValue/totalNetValue/gainPer，行内大量空串；content-type 是 text/html 但实为 JSON
- **判定 STALE**：同一时点商业源已披露 2026-12-07，官方只到 2026-12-04

### 2.5 同花顺（THS-01）

- 每类 6.0–6.2MB，JSONP g({...})；结构 data.info{count,up,down,ping,star,end} + data.data{f+code:{code,typename,name,type,net,totalnet,newnet,newtotalnet,newdate,net1,totalnet1,ranges,rate,...}}
- date=0（债券型）info={count:7806,star:"2026-12-07",end:"2026-12-04"}
- date=2026-12-04 → info={count:8377,star:"2026-12-04",end:"2026-12-03"}，8867 行
- 两文件 8867 行中 751 行完全相同、8116 行不同；且 date=2026-12-04 时部分行 net=null 而 net1/totalnet1 有值（例 f003401：date=0 → net=1.4396、newdate=2026-12-07、net1=1.4139；date=2026-12-04 → net=null、net1=1.4348），而 newdate 始终 2026-12-07
- **判定 PARTIAL**：能拿最新批量净值，但 date 参数不是「指定日期快照」，语义未定 → 不能按日期直接入库

### 2.6 新浪（SN）

- **SN-01** vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/Market_Center.getHQNodeData，3 个 node（etf/lof/close）各 100 行、26–32KB；字段 symbol,name,trade,pricechange,changepercent,buy,sell,settlement,open,high,low,volume,amount,code,ticktime,state；09:15 盘前 trade=0.000 而 settlement 有值 → 解析必须处理盘前 0。**这是场内成交价，不是场外净值**。Callback 参数须 urllib.parse.quote(cb, safe="")，原样拼 URL 会失败
- **SN-02** finance.sina.com.cn/realstock/company/sh510300/hisdata_klc2/klc_kl.js，200 / 50.8KB，内容是 var KLC_K2_sh510300="K2/..." 形式的压缩二进制字面量，需本地 KLC 解码器；不执行远端脚本。未完成解码 → PARTIAL（不虚报 PASS）

### 2.7 东财（EM）

- **EM-01** fund.eastmoney.com/pingzhongdata/{code}.js：110022 571KB，Data_netWorthTrend 3940 点（首 2010-08-27 y=1.0，末 x=1796572800000 即 2026-12-07 y=3.098 equityReturn=2.92），Data_ACWorthTrend 3940 点；161725 2807 点（末 y=0.6305 / acc 2.3466）
- **货基分支**：000198 无 Data_netWorthTrend，改用 Data_millionCopiesIncome（每万份收益）/ Data_sevenDaysYearIncome（七日年化）→ 解析必须分叉
- 解析要点：数组用括号配对截取；index('];') 与正则 \[\{.*?\}\] 都会失败
- **EM-02** fundf10.eastmoney.com/F10DataApi.aspx?type=lsjz：4 种参数（no_dates / per20_dates / sdate_only / rt_cache）全部 200 且 body 恒为 12B 的 var apidata= → **EMPTY，接口空壳**
- **EM-02b** api.fund.eastmoney.com/f10/lsjz?fundCode=110022&pageIndex=1&pageSize=20：TotalCount=3940，LSJZList 20 行，首行 FSRQ=2026-12-07 DWJZ=3.0980 JZZZL=2.92，与 TX-01 / DJ-01 / EM-01 完全一致 → EM-02 的可用同事实入口
- **EM-03** fundcomapi.tiantianfunds.com/mm/newCore/FundValuationLast：{"data":[{FCODE,SHORTNAME,NAV,GZTIME,GSZZL,GSZ,PDATE}],"errorCode":0,"success":true,"totalCount":31959}；批量 8 只时 161725 GSZ=0.6311/GSZZL=4.25、001632 1.9611/3.47、510300 4.0696/-0.29、159915 2.3168/-2.25，110022/000001/005827/000198 的 GSZ/GSZZL 为 null；**GZTIME 随采样时点推进**：09:19 盘前=2026-12-07 15:00，09:30:4x=09:27/09:28，09:47-09:49=09:47/09:48 → 是活的盘中估值，逐基金错峰、滞后墙钟约 2 分钟（详见第 4 节）
- **EM-03b** fundcomapi.tiantianfunds.com 同路径：200 / 1240B，与 eastmoney.com 域 1242B 同 payload → 同一后端，不构成独立容灾源

---

## 3. 净值跨源一致性（14 组配对，全部 0 分歧）

| code | nav_date | 参与源 | unit_nav | spread |
| --- | --- | --- | --- | --- |
| 110022 | 2026-12-07 | TX-01 / TX-02 / DJ-01 / DJ-03 / DJ-09 / EM-01 / EM-03 | 3.0980 | 0.0 |
| 000001 | 2026-12-07 | TX-01 / TX-02 / EM-03 | 1.0230 | 0.0 |
| 005827 | 2026-12-07 | TX-01 / EM-03 | 1.3802 | 0.0 |
| 161725 | 2026-12-07 | TX-01 / TX-03 / DJ-01 / DJ-03 / EM-01 / EM-03 | 0.6305 | 0.0 |
| 001632 | 2026-12-07 | TX-01 / EM-03 | 1.9577 | 0.0 |
| 040046 | 2026-12-04 | TX-01 / TX-03 | 7.3769 | 0.0 |
| 110022 | 2026-12-01~04 | EM-02b / TX-03 | 2.9820 / 2.9780 / … | 0.0 |

growth_pct 同样零分歧（TX-01 2.9236 vs DJ-01 2.9236 vs EM-02b 2.92 → 0.0036pp 精度差，非口径分歧）。

意义：三套独立商业源对同一事实零分歧 → 「多源容灾 + 交叉校验」在净值侧低风险、可立刻做；但也说明净值侧没有信息增益，新增源的价值只在可用性与时效冗余。

---

## 4. 实时估值专题（本次核心问题）

| 候选 | 现状 | 证据 |
| --- | --- | --- |
| 东财 EM-03 | **盘中可用，但覆盖分层** | 09:19 盘前 GZTIME=2026-12-07 15:00；09:30:4x 采样 09:27/09:28；09:47-09:49 采样 09:47/09:48 |
| 腾讯 TX-05 | **业务下线** | 24 次请求 body 恒 47B，{"code":21,"msg":"interface offline","data":[]} |
| 蛋卷 DJ 系 | 无估值端点 | 9 个端点全为净值/档案/业绩/交易规则 |
| 同花顺 THS-01 | 无估值字段 | 结构里只有 net/totalnet/rate，全为已披露净值 |
| 新浪 SN-01 | 场内价，非场外净值 | trade/settlement；09:15 盘前 trade=0 |
| 证监会 EID-01 | 官方披露，滞后 ≥1 交易日 | 官方 12-04 vs 商业 12-07 |

### 4.1 EM-03 覆盖率实测（2026-12-08 09:42 与 09:51 两轮）

| 抽样 | 行数 | 有 GSZ | 当日盘中 GZTIME | 含 指数/ETF/联接/LOF | 其余主动型 |
| --- | --- | --- | --- | --- | --- |
| THS 债券型 200 只（cov2_bond200） | 199 | 72（36.2%） | 72 | 70 / 85 = **82%** | 2 / 114 = **1.8%** |
| THS 抽样 60 只 + 14 只宽基 ETF（cov_mixed74） | 74 | 40（54.1%） | 40 | 39 / 46 = 85% | 1 / 28 = 3.6% |
| 同批 09:51 重采（cov3） | 74 | 40 | 40 | 同上 | 同上 |

实例：005064（ETF 联接 C）NAV 1.5061 / GSZ 1.5014 / GSZZL -0.31 / GZTIME 09:38；021259（债券指数）GSZ 1.0329 / GSZZL 0.0 / GZTIME 09:40；000916（主动混合）GSZ null。

### 4.2 刷新粒度与滞后

- 单批 74 只请求内 GZTIME 分布跨 3-4 分钟（09:38 / 09:40 / 09:41），说明逐基金错峰刷新，不是统一时刻快照。
- 09:42 与 09:51 两轮之间 GZTIME 整体前进约 10 分钟（09:38-09:41 → 09:48-09:51），证明盘中持续刷新。
- 与墙钟对比滞后约 2 分钟（09:30:41 采样拿到 09:28）。这是"估算值刷新"，不是逐笔行情。

### 4.3 分页与批量能力

pageIndex / pageSize 不被支持（返回 169B、单行 21.6ms），只能按 FCODES 传代码列表：74 只 286ms / 10.7KB，199 只 289ms / 28KB。全市场 3 万只不现实，但项目 universe（债券型约 8000 只、当前 8256）按 200 只/批约 40 批即可覆盖，2s 频控下约 80 秒。

### 4.4 对项目的直接含义

- **主动债基（筛选主战场）没有盘中估值**：抽样 114 只主动型只有 2 只有值，等于不可用。
- **债券指数基金 / ETF 联接有当日盘中估值**：可对这部分恢复"实时估值"展示（需新增 registry 条目 em03_valuation，现有 18 条里没有估值源）。
- 项目 publish/gate.py:532-534 的 valuation_unavailable（fundgz 已下线）结论**依然成立**，因为 fundgz 覆盖主动基金；但要补一句口径：不是"所有免费源都没有盘中估值"，而是"只有指数类有"。

可行替代（按可信度排序，详见 integration_audit.md 第 7 节）：

1. **指数/ETF/联接类：接 EM-03 做盘中估值**（P1），必须带 GZTIME 作为 as_of、打 estimated=true 标签、只做展示不进榜单排序。
2. **主动债基：放弃盘中口径，只发"最新已披露 + 披露时刻"**（P0，口径最干净）：债基净值当日 19:00–24:00 披露，现有 21:30 调度已覆盖。
3. **自建近似估值（仅特定品类，P2）**：主动债基用久期 × 中债指数 + 信用利差近似，必须打 estimated=true / as_of / method 三元标签，且永不进入榜单排序。

---

## 5. 免费性 / 鉴权 / 限流 / 稳定性

- 免费性：22 个端点全部无 api_key、无 OAuth、无订阅标识；无一返回 402/403 计费提示。许可条款未在响应中给出 → 按任务书要求记 UNKNOWN（不臆断可商用范围）
- 鉴权：noref 轮（去 Referer、去 X-Requested-With）下 TX-01 / DJ-01 / EM-03 / THS-01 / SN-01 / EID-01 全部 200 → 无鉴权、无 Cookie 依赖、无防盗链
- 限流迹象：本轮 124 次请求中 0 次 429/403；但 THS-01 单请求 6.2MB、1.3s 中位时延，批量轮询不可取；EID-01 必须 ≥6s 翻页
- 稳定性：EM-02 空载荷、TX-05 下线说明接口存在静默失效（HTTP 200 + 业务错误码）→ 任何接入必须校验 payload 语义，不能只看状态码

---

## 6. 同源重复与去重结论

| 组 | 成员 | 结论 |
| --- | --- | --- |
| 腾讯净值 | TX-01 / TX-02 | 同一后端，TX-02 只是批量形态 → 一个源 |
| 东财估值 | EM-03 / EM-03b | tiantianfunds.com 与 eastmoney.com 同 payload → 不是独立容灾 |
| 东财历史 | EM-01 / EM-02 / EM-02b | EM-01 与 EM-02b 同事实不同入口；EM-02 已空 → 用 2 个，EM-02 弃用 |
| 蛋卷 | DJ-01 / DJ-03 / DJ-04 / DJ-09 | 同一家不同视图，end_date/unit_nav 一致 → 可互为校验但非独立上游 |
| 跨源净值 | TX / DJ / EM / EID | TX/DJ/EM 在 2026-12-07 完全一致；EID 滞后 → 独立上游实际 3 家 + 1 家官方滞后源 |

---

## 7. 时效与质量矩阵

| 端点 | 最新数据日 | 相对 2026-12-08 | 说明 |
| --- | --- | --- | --- |
| TX-01 / TX-02 / TX-03 / EM-01 / EM-02b / DJ-01 / DJ-03 / DJ-09 | 2026-12-07 | T-1（正常） | 12-08 净值当日盘后才披露 |
| 040046（QDII） | 2026-12-04 | T-2 | QDII 结构性滞后 |
| EID-01 | 2026-12-04 | T-2 | 官方披露滞后 1 个交易日 |
| DJ-06 资产比例 | 2026-09-30 | 季报 | 结构性滞后，非故障 |
| EM-03 估值 | 2026-12-08 09:4x（盘中） | 实时（仅指数类） | GZTIME 逐基金错峰 1-4 分钟、滞后墙钟约 2 分钟；主动基金无值 |
| THS-01 | 2026-12-07 | T-1 | date 参数语义未定 |
| SN-01 | 2026-12-08 09:15 起 | 实时（场内） | 09:15 盘前 trade=0 |
| TX-05 | — | 下线 | 无数据 |

---

## 8. 限制与未验证项（不虚报）

1. SN-02 未解码：只验证了 200 + 50.8KB + KLC 字面量结构，未实现解码器 → PARTIAL
2. THS-01 的 date 语义未定：观察到两文件 8116 行不同且 net 会变 null，但无法从响应自证「指定日期快照」→ 不作为快照源
3. EID-01 的 gainPer/gainPerBai 单位未验证（百分点？比率？）→ 未使用
4. 许可条款 UNKNOWN：响应头与页面内均无授权声明，无法判定商用范围
5. 单 IP、单地域：家宽出口，不代表机房/IPv6/海外视角；限流阈值未做压力测试（本轮刻意低频）
6. 只覆盖 2026-12-08 一个交易日：未验证节假日、除权日、基金分红日行为
7. 000198（货基）多端点结构性缺失（TX-03 空、DJ-01 600001、EM-01 无净值趋势）→ 货基需单独数据通路
8. EM-03 覆盖率结论来自 2026-12-08 09:42/09:51 的 199 只债券型 + 74 只混合抽样，不是全市场普查；主动基金"1.8%"是抽样估计，未逐只验证
9. EM-03 未验证收盘后、夜间、节假日的 GZTIME 行为，也未验证分红/折算日的估算口径

---

## 9. 证据索引

~~~
audit/2026-12-api-audit/
├── probe.py                 探针（baseline / estimate T1|T2 / coverage / coverage_bond / coverage3 / refetch2 / variants / noref）
├── analyze.py               归约器（留存 body → api_test_results.json）
├── pcap.jsonl               124 条请求流水（状态码 / 字节 / 时延 / sha256 / ts_cn）
├── api_test_results.json    机器可读结果（22 端点 + 交叉验证 + 估值评估）
├── evidence/
│   ├── TX-01/ TX-02/ TX-03/ TX-04/ TX-05/
│   ├── DJ-01/ … DJ-09/
│   ├── EID-01/ THS-01/ SN-01/ SN-02/
│   └── EM-01/ EM-02/ EM-02b/ EM-03/ EM-03b/
└── drafts/source_map.md     源码映射（供 integration_audit.md 引用）
~~~

每条结论都能定位到 evidence/ 下的原始 body 或 pcap.jsonl 的一行；失败项保留原报文，未做补写。
