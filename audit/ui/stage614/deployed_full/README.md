# Fundana UI 截图与证据包（Stage 6.14 / 1.0.24）

采集时间：2026-12-11T13:28:29.490Z
采集对象：生产部署 http://127.0.0.1:8091/ （镜像 fundana:1.0.24，本地回环地址，不含任何局域网地址）
视口：桌面 1440x900、移动 390x844

## 内容

| 文件 | 说明 |
| --- | --- |
| *.png | 38 张截图：15 个路由桌面版 + 9 个榜单切换 + 6 组基金详情标签 + 搜索/更多菜单 + 4 个移动端路由 |
| screenshot_index.json | 每张截图的路由、视口、h1、表数量、首行位置、采集时间 |
| route_inventory.json | 15 个路由的 hash、实际调用的 API、按钮/输入、可达性；对比页无 API 调用单独注明 |
| feature_entry_matrix.json | 13 个功能的用户目标/API/路由/操作/副作用/可达/可用/断言，本次 12 通过 1 未通过 |
| user_journeys.json | 4 条用户旅程的逐步截图与期望 |

## 这次采集发现的问题（未修，记入报告）

- UI-F13 对比页在未选基金时 text_len 只有 77，且没有显式空态元素，是空白页。
- desktop_compare.png 与 desktop_diagnostics.png 都没有表格：前者依赖本地选择，后者依赖诊断数据是否存在。
- 移动端基金详情 first_row_top 为 946，首屏只能看到 hero，需滚动才见第一张表。

## 复现

    curl -s http://127.0.0.1:8091/api/v1/healthz
    node audit/ui/stage614/_tools/capture_full.mjs
    node audit/ui/stage614/_tools/route_facts.mjs
    python audit/ui/stage614/build_ui_evidence.py

断言口径：所有 pass 都来自本次真实 DOM 读数（表数量、首行位置、可见列数、导航矩形相交检测），
没有用「有入口即视为可用」的替代判断。
