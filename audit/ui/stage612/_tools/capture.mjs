import { start } from "./cdp.mjs";
import fs from "node:fs";

const BASE = "http://127.0.0.1:8091/";
const OUT = "C:/Users/nick/Documents/fund/fund/audit/ui/stage612/baseline";
const TOOLS = "C:/Users/nick/Documents/fund/fund/audit/ui/stage612/_tools";
fs.mkdirSync(OUT, { recursive: true });

const ROUTES = [
  ["01_overview", "#/overview", "概览"],
  ["02_rankings", "#/rankings", "榜单"],
  ["03_tracker", "#/tracker", "跟踪"],
  ["04_compare", "#/compare", "对比"],
  ["05_watchlist", "#/watchlist", "自选"],
  ["06_locked", "#/locked", "持有期"],
  ["07_research", "#/research", "研究"],
  ["08_diagnostics", "#/diagnostics", "诊断"],
  ["09_quality", "#/quality", "质量"],
  ["10_alerts", "#/alerts", "告警"],
  ["11_api_health", "#/api-health", "API健康"],
  ["12_forward", "#/forward", "前瞻"],
  ["13_report", "#/report", "报告"],
  ["14_runs", "#/runs", "运行"],
  ["15_database", "#/database", "数据库"],
  ["16_fund", "#/fund/472007", "基金详情"],
];

const s = await start({ userDataDir: TOOLS + "/profile-c1" });
const consoleErrs = [];
s.on("Runtime.exceptionThrown", (p) => consoleErrs.push(String(p?.exceptionDetails?.exception?.description || p?.exceptionDetails?.text).slice(0, 300)));
s.on("Log.entryAdded", (p) => { if (p?.entry?.level === "error") consoleErrs.push(p.entry.text.slice(0, 300)); });
await s.send("Log.enable").catch(() => {});

async function settle(ms = 400) {
  await s.waitFor("!document.querySelector('#main .loading')", 20000, 300);
  await new Promise((r) => setTimeout(r, ms));
}

const outline = [];
try {
  await s.setViewport(1440, 900);
  await s.goto(BASE + ROUTES[0][1], 2500);
  await settle(800);

  for (const [id, hash, name] of ROUTES) {
    await s.eval(`location.hash = "${hash}"`);
    await new Promise((r) => setTimeout(r, 300));
    await settle(900);
    await s.eval("window.scrollTo(0,0)");
    await new Promise((r) => setTimeout(r, 200));
    const info = await s.eval(`(() => {
      const q = (sel) => Array.from(document.querySelectorAll(sel)).map(e => (e.innerText||"").trim()).filter(Boolean);
      const main = document.getElementById("main");
      return {
        hash: location.hash,
        h1: (main.querySelector("h1")||{}).innerText || "",
        h2: q("#main h2, #main h3"),
        buttons: Array.from(main.querySelectorAll("button")).map(b => (b.innerText||"").trim()).filter(Boolean),
        selects: Array.from(main.querySelectorAll("select")).map(sel => ({ id: sel.id, label: (sel.closest("label")||{}).innerText || "", val: sel.value, opts: sel.options.length })),
        inputs: Array.from(main.querySelectorAll("input")).map(i => ({ type: i.type, id: i.id, ph: i.placeholder || "" })),
        tables: main.querySelectorAll("table").length,
        rows: main.querySelectorAll("tbody tr").length,
        details: main.querySelectorAll("details").length,
        tabs: q("#main .tabs .tab"),
        textLen: main.innerText.length,
        scrH: document.documentElement.scrollHeight,
        scrollW: document.documentElement.scrollWidth,
        errs: q("#main .err"),
        warns: q("#main .notice.warn"),
        loading: main.querySelectorAll(".loading").length,
        empty: /暂无|没有|未发布|尚未|无可用/.test(main.innerText.slice(0,3000))
      };
    })()`);
    const shot = `${OUT}/${id}_desktop.png`;
    await s.shot(shot);
    info.id = id; info.route = hash; info.page_name = name; info.shot = shot;
    outline.push(info);
    console.log(id, "|", info.h1.slice(0, 30), "| h2:", info.h2.length, "| rows:", info.rows, "| h:", info.scrH, "| err:", info.errs.length, "| warn:", info.warns.length);
  }
} finally {
  fs.writeFileSync(TOOLS + "/outline.json", JSON.stringify({ outline, consoleErrs }, null, 1));
  await s.close();
}
