## 三态记录（代码实现 / 隔离验证 / 生产生效）

用户要求：**FIXED ≠ 生产风险已消失**。下表按三列分别记录，任何一列为 ✗ 都不得在对外材料里说"已解决"。

| ID | 代码实现 | 隔离验证 | 生产生效 |
| --- | --- | --- | --- |
| F-01 门禁读对证据 | ✓ gate/cross/runcontext | ✓ 事故行回放 block、批次可读 | ✗ 未部署 |
| F-02 soft 吞日期 | ✓ 分支重排 + 证据分级 | ✓ 3,133 条复现、修复后 0.98% | ✗ 未部署 |
| F-03 快照不可变 | ✓ run_context_v2 | ✓ test_run_snapshot 9 项 + 回放 | ✗ 表尚未建 |
| F-04 有效净值日单口径 | ✓ universe.coverage_report | ✓ HealthPoolTest + daily 空值失败 | ✗ 未部署 |
| F-05 新基金永久排除 | ✓ no_nav_never 进分母 | ✓ ThreePoolTest / DiscoverGapsTest | ✗ 真实 236 只待部署后审计 |
| F-06 缺口发现盲区 | ✓ discover_gaps 三类 | ✓ DiscoverGapsTest 5 项 | ✗ 未部署 |
| F-07 阈值可用性 | ✓ 7 项必要阈值 | ✓ TestThresholdAvailability | ✗ 未部署 |
| F-08 PIT | ✓ metrics/pit.py + 门禁 | ✓ test_batch_d | ✗ 无历史快照数据 |
| F-09 备份 | ✓ backup.py + 周期触发 | ✓ 一致体 21m40s + 恢复 770.6s | ✗ 生产首轮待跑 |
| F-10 raw 证据身份 | ✓ origin/replaces_sha | ✓ RawEvidenceTest | ✗ 生产巡检待部署后 |
| F-11 互斥 | ✓ lock.py + fence | ✓ test_daily_lock 6 + LockTest 11 | ✗ 锁表尚未建 |
| F-12 空榜 | ✓ formal_only + 作用域判定 | ✓ 21 项 guard 测试 | ✗ 未部署 |
| F-13 verify 联合校验 | ✓ verify_db 13 类问题码 | ✓ VerifyDbTest 4 项 | ✗ 未部署 |
| F-14 官方回滚 | ✓ forward_republish | ✓ RecoveryTest 7 项 | ✗ 未部署 |
| F-15/F-22 阈值批次绑定 | ✓ 0047 + resolve_batch_id | ✓ TestBatchConfigBinding | ✗ 未部署 |
| F-16 健康双口径 | ✓ _nav_block 重写 | ✓ test_ops_health 47 项 | ✗ 未部署 |
| F-17 镜像卫生 | ✓ hygiene + LABEL | ✓ 构建期拦截 + 121 py 全等 | ✗ 生产容器仍是 1.0.1 |
| F-18 文档矛盾 | ✓ 三处校正 + 附录 B | ✓ 本文件与 §8 校正 | — 文档项 |
| F-19 跨源统计 | ✓ 批次/vendor/去重 | ✓ test_validation_batch 10 项 | ✗ 未部署 |
| F-20 跨源告警 | ✓ coverage_alarm | ✓ test_batch_d | ✗ 未部署 |
| F-21 无人值守 | ✗ 未改 | ✗ | ✗ DEFERRED |
| F-23 历史毒化行 | ✓ 三重防御 | ✓ TestBatchConfigBinding | ✗ 库内仍留 4 批（有意保留） |

### 测试数口径

- 第四阶段基线：**907** 项通过（skipped 11）。
- Stage 5.1 当前：**1,040** 项通过（skipped 11，209.7s），**净增 133** 项（1,040−907；17:05 版写的"1028−907=117"既用了旧基数也算错了差值，作废）。
- 专项测试"142 项"指 9 个新模块自身的用例合计，与全量回归的净增数不是同一概念，不要相加。
