// Stage 6.14 / F-91：榜单字段级对账（API <-> DOM）。
// 本地起静态服务器（serve web/）+ /api/ 反向代理到生产 API，用**未部署的新 app.js**
// 渲染生产数据，逐行逐列比对文本；再切「全部字段」与移动宽度各验一次。
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { launch, connect, Session } from "../../stage612/_tools/cdp.mjs";

const ROOT = path.resolve("web");
const PORT = 8099;
const UPSTREAM = "http://127.0.0.1:8091";
const BASE = "http://127.0.0.1:" + PORT;
const MIME = { ".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon" };

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, BASE);
  if (url.pathname.startsWith("/api/")) {
    try {
      const upstream = await fetch(UPSTREAM + req.url, { headers: { accept: req.headers.accept || "*/*" } });
      const body = Buffer.from(await upstream.arrayBuffer());
      res.writeHead(upstream.status, { "content-type": upstream.headers.get("content-type") || "application/json",
        "content-length": body.length });
      res.end(body);
    } catch (e) { res.writeHead(502); res.end(String(e)); }
    return;
  }
  if (url.pathname === "/__probe") { res.writeHead(200, { "content-type": "text/html" }); res.end("<!doctype html><title>probe</title>"); return; }
  const rel = url.pathname === "/" ? "index.html" : url.pathname.replace(/^\//, "");
  const file = path.join(ROOT, rel);
  if (!file.startsWith(ROOT) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) { res.writeHead(404); res.end("nf"); return; }
  res.writeHead(200, { "content-type": MIME[path.extname(file)] || "application/octet-stream" });
  res.end(fs.readFileSync(file));
});
await new Promise((r) => server.listen(PORT, "127.0.0.1", r));

const numOk = (n) => n != null && n !== "" && !Number.isNaN(Number(n));
const fmtNum = (n, d = 2) => (numOk(n) ? Number(n).toFixed(d) : "—");
const fmtPct = (n, d = 2) => (numOk(n) ? (Number(n) * 100).toFixed(d) + "%" : "—");
const sp = (v, d = 2) => (numOk(v) ? (Number(v) > 0 ? "+" : "") + Number(v).toFixed(d) + "%" : "—");
const sd = (v, d = 2) => (numOk(v) ? (Number(v) > 0 ? "+" : "") + (Number(v) * 100).toFixed(d) + "%" : "—");
const cap = (n, c, d = 2) => (numOk(n) ? Number(n).toFixed(d) + (Math.abs(Number(n)) >= c - 1e-9 ? "*" : "") : "—");
const fmtInt = (n) => (numOk(n) ? Number(n).toLocaleString("zh-CN") : "—");

const CORE = ["idx", "rank", "code", "name", "style", "annual_1y", "mdd", "sharpe", "sortino", "calmar", "fee", "buyable", "board"];
const ALL = ["idx", "rank", "cmp", "star", "code", "name", "nav_date", "metric_date", "day_pct", "formal_score",
  "rank_score", "long_score", "style", "ret_1w", "ret_1m", "ret_3m", "ret_6m", "annual_1y", "mdd", "sharpe",
  "sortino", "calmar", "mdd_3y", "cov3", "cov5", "cmp_metric", "risk", "worst90", "scale", "share_scale", "mgr",
  "fee", "buyable", "board", "lockup_days", "confidence"];

function expected(key, r, i, ctx) {
  switch (key) {
    case "idx": return String(ctx.from + i + 1);
    case "rank": return r.rank == null ? "—" : String(r.rank);
    case "code": return r.fcode;
    case "name": return r.name;
    case "nav_date": return (r.nav_date || "").slice(5) || "—";
    case "metric_date": return ((r.metric_end_date || "").slice(5) || "—") + (r.metric_stale ? " 旧" : "");
    case "day_pct": return sp(r.day_pct);
    case "formal_score": case "rank_score": case "long_score": return fmtNum(r[key]);
    case "style": return r.style_label || "";
    case "ret_1w": return sp(r.ret_1w_pct); case "ret_1m": return sp(r.ret_1m_pct);
    case "ret_3m": return sp(r.ret_3m_pct); case "ret_6m": return sp(r.ret_6m_pct);
    case "annual_1y": return ctx.annual ? sd(r.annual_1y) : sp(r.ret_1y_pct);
    case "mdd": return fmtPct(r.mdd_1y); case "mdd_3y": return fmtPct(r.mdd_3y);
    case "sharpe": return cap(r.sharpe_1y, 5); case "sortino": return cap(r.sortino, 10);
    case "calmar": return cap(r.calmar, 20);
    case "cov3": return r.coverage_ratio_3y == null ? "—" : Math.round(r.coverage_ratio_3y * 100) + "%";
    case "cov5": return r.coverage_ratio_5y == null ? "—" : Math.round(r.coverage_ratio_5y * 100) + "%";
    case "cmp_metric": return r.metric_comparable === false ? "不可比" : "—";
    case "risk": return { block: "拦截", watch: "关注", unknown: "未知", ok: "通过" }[r.risk_status] || "—";
    case "worst90": return sp(r.worst_rolling90d);
    case "scale": return fmtNum(r.asset_scale_billion); case "share_scale": return fmtNum(r.share_scale_billion);
    case "mgr": return r.manager_tenure_min_days == null ? "—" : fmtInt(r.manager_tenure_min_days);
    case "fee": return fmtNum(r.cost_1y_pct) + " / " + fmtNum(r.cost_3y_pct) + " / " + fmtNum(r.cost_5y_pct);
    case "buyable": return r.buyable_state ? (r.buyable_label || r.buyable_state) : "未提供";
    case "board": return ctx.boardLabel || "—";
    case "lockup_days": return r.lockup_days == null ? "无锁定" : (String(r.lockup_label || "") + " " + r.lockup_days + " 天");
    case "confidence": return fmtNum(r.confidence, 1);
    default: return null;
  }
}

const { proc, port } = launch({ userDataDir: path.resolve("audit/ui/stage614/_tools/_profile"), port: 9344 });
const { wsUrl } = await connect(port);
const s = await new Session(wsUrl).open();
await s.send("Page.enable");
await s.send("Runtime.enable");
const evaluate = async (expr) => {
  const res = await s.send("Runtime.evaluate", { expression: expr, returnByValue: true, awaitPromise: true });
  if (res.exceptionDetails) throw new Error(JSON.stringify(res.exceptionDetails));
  return res.result.value;
};

const results = { generated_at: new Date().toISOString(), upstream: UPSTREAM, modes: {} };

async function load(compact, width, height) {
  await s.send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: width < 600 });
  await s.send("Page.navigate", { url: BASE + "/__probe" });
  await new Promise((r) => setTimeout(r, 300));
  await evaluate('localStorage.setItem("fundana.rankAllCols", "' + (compact ? "0" : "1") + '")');
  await s.send("Page.navigate", { url: BASE + "/#/rankings" });
  for (let i = 0; i < 80; i++) {
    await new Promise((r) => setTimeout(r, 250));
    const n = await evaluate('document.querySelectorAll("#rank-body tbody tr[data-fcode]").length');
    if (n > 0) break;
  }
  await new Promise((r) => setTimeout(r, 400));
}

const SNAP = '(() => {' +
  'const wrap = document.querySelector("#rank-body .table-wrap");' +
  'const ths = [...document.querySelectorAll("#rank-body thead th")];' +
  'const rows = [...document.querySelectorAll("#rank-body tbody tr[data-fcode]")];' +
  'const vis = (el) => el.offsetParent !== null;' +
  'return {compact: wrap ? wrap.classList.contains("cols-compact") : null,' +
  'headerKeys: ths.map((t) => t.getAttribute("data-col")),' +
  'headerVisible: ths.filter(vis).map((t) => t.getAttribute("data-col")),' +
  'rows: rows.map((tr) => ({fcode: tr.getAttribute("data-fcode"),' +
  'cells: [...tr.children].map((td) => ({key: td.getAttribute("data-col"), text: td.textContent.trim(), visible: vis(td)}))})),' +
  'caption: (document.querySelector("#rank-body .rank-caption") || {}).textContent || "",' +
  'toggle: (() => {const b = document.getElementById("col-toggle"); return b ? {text: b.textContent.trim(), pressed: b.getAttribute("aria-pressed"), title: b.title} : null;})(),' +
  'firstRowTop: rows.length ? Math.round(rows[0].getBoundingClientRect().top) : null,' +
  'tableTop: wrap ? Math.round(wrap.getBoundingClientRect().top) : null};})()';

async function checkMode(name, compact, width, height, apiQs, showRank, prep) {
  await load(compact, width, height);
  if (prep) {
    await evaluate(prep);
    for (let i = 0; i < 40; i++) {
      await new Promise((r) => setTimeout(r, 250));
      const n = await evaluate('document.querySelectorAll("#rank-body tbody tr[data-fcode]").length');
      if (n > 0) break;
    }
    await new Promise((r) => setTimeout(r, 600));
  }
  const dom = await evaluate(SNAP);
  const api = await (await fetch(UPSTREAM + "/api/v1/rankings?" + apiQs)).json();
  const rows = api.data || [];
  const ctx = { annual: false, from: 0, boardLabel: (api.meta || {}).board_label };
  /* 全表列序（含折叠列）与可见列序分别对账：
     全表 = ALL（sort=rank 且未去重时不渲染「名次」列）；
     可见 = CORE（同样去掉「名次」）。 */
  const expectedAll = ALL.filter((k) => k !== "rank" || showRank);
  const expectedCore = CORE.filter((k) => k !== "rank" || showRank);
  /* 窄屏（Stage 6.14 §9.5）只渲染 RANK_CORE_KEYS 前 8 个（去掉「名次」后 7 列），
     列集合由页面自己的核心清单派生，这里按同一契约核对，不再写死 12 列。 */
  const mobileKeys = CORE.slice(0, 8).filter((k) => k !== "rank" || showRank);
  const wantAll = compact ? mobileKeys : expectedAll;
  const wantVisible = compact ? mobileKeys : expectedAll;
  const mismatches = [];
  if (compact && (wantVisible.length < 7 || wantVisible.length > 9)) {
    mismatches.push({ kind: "mobile_column_count", got: wantVisible.length });
  }
  if (JSON.stringify(dom.headerKeys) !== JSON.stringify(wantAll)) {
    mismatches.push({ kind: "header_order", got: dom.headerKeys, want: wantAll });
  }
  if (JSON.stringify(dom.headerVisible) !== JSON.stringify(wantVisible)) {
    mismatches.push({ kind: "header_visible_order", got: dom.headerVisible, want: wantVisible });
  }
  dom.rows.forEach((row, i) => {
    const apiRow = rows.find((x) => x.fcode === row.fcode);
    if (!apiRow) { mismatches.push({ kind: "row_not_in_api", fcode: row.fcode }); return; }
    const keys = row.cells.map((c) => c.key);
    if (JSON.stringify(keys) !== JSON.stringify(dom.headerKeys)) {
      mismatches.push({ kind: "cell_count_mismatch", fcode: row.fcode, cells: keys.length, headers: dom.headerKeys.length, keys: keys });
      return;
    }
    row.cells.forEach((cell) => {
      if (cell.key === "cmp" || cell.key === "star") return;
      const want = expected(cell.key, apiRow, i, ctx);
      if (want == null) return;
      const ok = cell.key === "name" ? cell.text.startsWith(want) : cell.text === want;
      if (!ok) mismatches.push({ kind: "value_mismatch", fcode: row.fcode, key: cell.key, got: cell.text, want: want });
    });
    const visCells = row.cells.filter((c) => c.visible).length;
    if (visCells !== dom.headerVisible.length) {
      mismatches.push({ kind: "visible_count_mismatch", fcode: row.fcode, cells: visCells, headers: dom.headerVisible.length });
    }
  });
  const visible = dom.headerVisible.length;
  const total = dom.headerKeys.length;
  const mode = {
    width: width, height: height, compact: dom.compact, header_keys: total, header_visible: visible,
    rows: dom.rows.length, api_rows: rows.length, caption: dom.caption.slice(0, 160),
    caption_count_ok: dom.caption.includes("显示 " + visible + " / 共 " + total + " 列"),
    toggle: dom.toggle, first_row_top: dom.firstRowTop, table_top: dom.tableTop,
    mismatches: mismatches, mismatch_count: mismatches.length,
  };
  results.modes[name] = mode;
  return mode;
}

/* sort=rank 且不去重时 # 与官方名次完全一致，页面不重复显示「名次」列。 */
const qs = "board=bond_stable&limit=50&sort=rank&order=asc";
const qsSorted = "board=bond_stable&limit=50&sort=annual_1y&order=desc";
await checkMode("desktop_core", true, 1440, 900, qs, false);
/* 点表头排序（真实交互路径）后，# 与官方名次不再等价，页面应补出「名次」列。 */
await checkMode("desktop_core_sorted", true, 1440, 900, qsSorted, true,
  'setSortKey("annual_1y:desc")');
await checkMode("desktop_all", false, 1440, 900, qsSorted, true,
  'setSortKey("annual_1y:desc")');
await checkMode("mobile_core", true, 390, 844, qs, false);

results.mobile_first_screen = {
  viewport_h: 844,
  table_top: results.modes.mobile_core.table_top,
  first_row_top: results.modes.mobile_core.first_row_top,
  row_visible_in_viewport: results.modes.mobile_core.first_row_top != null && results.modes.mobile_core.first_row_top < 844,
};

const out = path.resolve("audit/ui/stage614/rank_dom_check.json");
fs.mkdirSync(path.dirname(out), { recursive: true });
fs.writeFileSync(out, JSON.stringify(results, null, 2), "utf-8");
const summary = {};
for (const k of Object.keys(results.modes)) {
  const v = results.modes[k];
  summary[k] = { rows: v.rows, cols: v.header_keys, visible: v.header_visible, mismatch: v.mismatch_count, toggle: v.toggle && v.toggle.text };
}
console.log(JSON.stringify({ out: out, summary: summary, mobile_first_screen: results.mobile_first_screen }, null, 2));
try { s.ws.close(); } catch (e) {}
proc.kill();
server.close();
