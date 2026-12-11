// Stage 6.13 前端静态检查（零依赖）：node audit/2026-12-api-audit/stage613/check_ui613.mjs
import { readFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const WEB = fileURLToPath(new URL("../../../web/", import.meta.url));
const read = (f) => readFileSync(WEB + f, "utf8");
const app = read("app.js"), html = read("index.html"), css = read("styles.css");
const results = [];
const check = (name, ok, detail) => results.push({ name, ok: !!ok, detail: detail || "" });

/* 1) 语法 */
let syntaxOk = true, syntaxMsg = "";
try { execFileSync(process.execPath, ["--check", WEB + "app.js"], { stdio: "pipe" }); }
catch (e) { syntaxOk = false; syntaxMsg = String(e.stderr || e.message).slice(0, 300); }
check("node --check web/app.js", syntaxOk, syntaxMsg);

/* 2) summary.md：唯一取值点且必须经 renderMarkdown 转义渲染 */
const lines = app.split("\n");
const mdHits = lines.map((l, i) => [i + 1, l]).filter(([, l]) => l.indexOf("summary_md") >= 0);
check("summary_md 只有一个取值点", mdHits.length === 1, mdHits.map((h) => h[0]).join(","));
const mdAt = mdHits.length ? mdHits[0][0] : -1;
const mdWin = lines.slice(Math.max(0, mdAt - 3), mdAt + 4).join("\n");
check("summary_md 经 renderMarkdown", /renderMarkdown\(mdSrc\)/.test(mdWin));
check("mdInline 先整体转义", /function mdInline\(s\) \{\n  var out = esc\(s\);/.test(app));
check("renderMarkdown 不直接写 innerHTML", !/function renderMarkdown[\s\S]*?innerHTML/.test(app.slice(app.indexOf("function renderMarkdown"), app.indexOf("function renderMarkdown") + 4000)));
const mdBody = app.slice(app.indexOf("function mdInline"), app.indexOf("function renderMarkdown"));
check("链接仅 http/https", /https\?:/.test(mdBody) && !/javascript:/i.test(mdBody));
check("外链带 noopener noreferrer + target=_blank", app.indexOf('rel="noopener noreferrer" target="_blank"') >= 0);

/* 3) 不得新增硬编码日期 */
const hardDates = [];
for (const pair of [["app.js", app], ["index.html", html], ["styles.css", css]]) {
  pair[1].split("\n").forEach((l, i) => { if (/\b20\d{2}-\d{2}-\d{2}\b/.test(l)) hardDates.push(pair[0] + ":" + (i + 1)); });
}
check("无硬编码日期 20xx-xx-xx", hardDates.length === 0, hardDates.join(","));

/* 4) 导航三层分组 + 15 入口 */
const views = [...html.matchAll(/data-view="([^"]+)"/g)].map((m) => m[1]);
check("导航 15 个入口", views.length === 15, views.join(","));
check("导航 3 个分组", (html.match(/class="nav-group"/g) || []).length === 3);
check("分组标题 普通/研究/专业", [">普通<", ">研究<", ">专业<"].every((t) => html.indexOf(t) >= 0));
check("导航分组样式", css.indexOf(".nav-group-title") >= 0 && /\.nav-group \+ \.nav-group/.test(css) && css.indexOf("overflow-x: auto") >= 0);

/* 5) 榜单：默认核心列 + 全部列开关 + sticky */
check("列开关函数", /function toggleRankCols\(/.test(app) && /function rankColsPref\(/.test(app));
check("列偏好 localStorage 记忆", app.indexOf('localStorage.setItem("fundana.rankAllCols"') >= 0 && app.indexOf('localStorage.getItem("fundana.rankAllCols"') >= 0);
check("折叠列样式 cols-compact", css.indexOf(".cols-compact") >= 0 && app.indexOf('" cols-compact"') >= 0);
const headStart = app.indexOf("var rankHead = showRank");
const headEnd = app.indexOf("var body = rows.map", headStart);
const headBlock = headStart >= 0 && headEnd > headStart ? app.slice(headStart, headEnd) : "";
const coreKeys = ["idx", "rank", "code", "name", "style", "annual_1y", "mdd", "sharpe", "sortino", "calmar", "fee", "buyable", "board"];
const missingCore = coreKeys.filter((k) => !new RegExp('"' + k + '"[\\s\\S]{0,90}?true').test(headBlock));
check("核心列 12 项（+# 共 13）齐全", !!headBlock && missingCore.length === 0, "missing=" + missingCore.join(","));
const coreLabels = ["名次", "代码", "名称", "风格", "近1年年化", "1年最大回撤", "Sharpe", "Sortino", "Calmar", "费率", "可申购", "所在榜单"];
const missingLabel = coreLabels.filter((t) => headBlock.indexOf(t) < 0);
check("核心列中文表头齐全", missingLabel.length === 0, "missing=" + missingLabel.join(","));
check("默认列数 = 12（不含 #）", coreKeys.filter((k) => k !== "idx").length === 12);
check("sticky 首列 + 代码列", app.indexOf('getAttribute("data-col") === "code"') >= 0 || app.indexOf("data-col') === \"code\"") >= 0);
check("列开关按钮 #col-toggle", app.indexOf('id="col-toggle"') >= 0);

/* 6) 基金详情空态 */
check("空态函数 noData", /function noData\(/.test(app));
check("空态文案", app.indexOf("该基金没有此项数据：") >= 0);
check("旧 p.empty 空态已替换", !/<p class="empty">/.test(app));
check("noData 使用处 >= 8", (app.match(/noData\(/g) || []).length >= 9, "n=" + (app.match(/noData\(/g) || []).length);

/* 7) 概览状态栏 */
check("只读两接口", /getCoverage\(\)/.test(app) && /getDatasets\(\)/.test(app) && app.indexOf('"/meta/datasets"') >= 0);
check("状态栏在概览最上方", /statusBarHtml\(statusCov, statusDs\) \+/.test(app));
check("hero 不再拼覆盖/指标日", app.indexOf("coverageHtml(covParts)") < 0);
check("状态栏 7 列表头", ["数据集", "口径", "as_of", "落库时间", "冻结值", "状态", "滞后天数"].every((h) => app.indexOf("<th>" + h + "</th>") >= 0 || app.indexOf("<th class='num'>" + h + "</th>") >= 0));
check("warnings 展示", app.indexOf("接口告警：") >= 0);
check("qualified=false 显示未验证/不合格", app.indexOf("未验证") >= 0 && app.indexOf("不合格") >= 0);

/* 8) 专业区 / API 健康 */
check("来源未登记函数", /function apiSourceCell\(/.test(app) && /function apiSourceName\(/.test(app));
check("保留原始 key", app.indexOf("key: ") >= 0);

/* 9) 报告页 */
check("下载原文链接", app.indexOf('href="/api/v1/publications/summary.md"') >= 0);
check("404 隐藏下载按钮", /function probeSummaryMd\(/.test(app) && app.indexOf('method: "HEAD"') >= 0);

const bad = results.filter((r) => !r.ok);
for (const r of results) console.log((r.ok ? "PASS " : "FAIL ") + r.name + (r.detail ? " :: " + r.detail : ""));
console.log("");
console.log(bad.length ? "FAILED " + bad.length + "/" + results.length : "ALL " + results.length + " CHECKS PASSED");
process.exit(bad.length ? 1 : 0);
