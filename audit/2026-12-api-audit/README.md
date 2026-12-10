# 报告已统一到 `audit/reports/`

本目录（`audit/2026-12-api-audit/`）现在只保留**证据、数据与脚本**：原始 HTTP 响应、库副本、回放与探针脚本、逐阶段 JSON 明细。

所有**报告**（主报告、结构化结果、缺陷矩阵、下一阶段计划、生产验收台账）已迁至：

```
fund/audit/reports/current/
```

历史阶段报告在 `fund/audit/reports/archive/`。索引与更新规则见 `fund/audit/reports/README.md`。

迁移时间：2026-12-10。
