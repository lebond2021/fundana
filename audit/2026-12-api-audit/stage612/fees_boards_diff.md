# 费用 / 份额 / 榜单 diff（P1）

生成：2026-12-11 10:59 +08:00 · git fcd9d19 · production-readonly
证据：`fees_boards_diff.json`（probe_fees_boards.py）

## 结论

1. **六档赎回费边界统一，跨档矛盾基金 0 只**。解析规则：对 d∈{30,90,180,365,1095,1825} 取 days_lo≤d≤days_hi 的档位中 days_lo 最大者；能解析 ≥2 个档位的基金里，没有一只出现「持有越久费率反而更高」。边界费率分布高度集中：30 天 0.0% 7,056 只 / 0.1% 746 / 0.5% 218；365 天 0.0% 7,818 / 0.05% 245；1095 与 1825 天 0.0% 均 8,169+。
2. **1,583 只「无天数档位」= 有 redemption 档位行、但所有档位 days_lo 与 days_hi 全为 NULL**（金额分档或 '---' 占位），**不是「无记录」也不是「无事件证据」**。另有 6,976 只有 ≥1 个天数档；85 只有 meta 无 redemption 行；全库 9,215 只中 857 只完全没有任何 redemption 行。
3. **F-63（020060/020061）本轮实例已消失，但跨榜同族仍普遍**。同族 鹏扬基金::鹏扬淳旭债券，020060=A 类 is_primary=1，020061=C 类 is_primary=0；020060 只进 bond_core（被 formal_target_trim 从 stable 剔除），020061 停在 L7 未达 L9，本轮无任何榜。gen97 时是 020060 core + 020061 rookie。当前 31 个 family 跨 ≥2 榜（prev 34 个），最多一个跨 5 榜。
4. **coupled vs independent 的完整 diff**：现产 coupled = stable 33 / enhanced 11（8 榜共 267 只）。independent 关掉 coupled 配额（即不触发 formal_target_trim，family/company 去重保留）→ stable min(68,50)=50（+17）、enhanced min(11,20)=11（+0）。若再放开 family 去重 → enhanced 16（+5，名单 006208/005139/519189/015370/020012）。
5. **新增 17 只 stable 就是 trim examples 的前 17 只**（池内顺序）：006496,006070,016607,002864,040040,003078,019954,005350,020092,006645,020060,000015,004555,006073,008646,530021,013951。020060 就在其中，说明 F-63 的 A 类是被配额挤出 stable 的。
6. **八榜成员数**：watch 106、core 43、stable 33、rookie 30、long 20、locked 14、enhanced 11、core10 10（合计 267）。相对 prev run（20261209T213912-screen-4f437f）：enhanced 0→11、long 0→20、watch 62→106，stable 56→33。

## 关键数字

| 阶段 | stable | enhanced |
|---|---|---|
| L9 合格池 | 137 | 16 |
| family_rep_lost | −30 | −5 |
| company_cap | −39 | 0 |
| formal_target_trim | −35 | 0 |
| 发布（coupled）| 33 | 11 |
| independent（保留去重）| 50 (+17) | 11 (+0) |

## 与任务书冲突

- 「1,583 只无天数档位」的真实含义是「档位存在但无天数区间」，与「无事件证据」是两件事：857 只才是真的无 redemption 记录。
- 六档可判比例按基金算是 6,976/8,559 = 81.5%（报告写 79.6%，分母口径不同）。
