// Minimal CDP driver: launch chrome headless, attach to page target, run commands.
import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

const CHROME = "C:/Program Files/Google/Chrome/Application/chrome.exe";

export function launch({ userDataDir, port = 9333, width = 1440, height = 900 }) {
  fs.rmSync(userDataDir, { recursive: true, force: true });
  fs.mkdirSync(userDataDir, { recursive: true });
  const args = [
    "--headless=new",
    "--disable-gpu",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-extensions",
    "--disable-background-networking",
    "--hide-scrollbars",
    `--window-size=${width},${height}`,
    `--remote-debugging-port=${port}`,
    `--user-data-dir=${userDataDir}`,
    "about:blank",
  ];
  const proc = spawn(CHROME, args, { stdio: ["ignore", "pipe", "pipe"] });
  proc.stderr.on("data", () => {});
  return { proc, port };
}

export async function connect(port, timeoutMs = 20000) {
  const t0 = Date.now();
  for (;;) {
    try {
      const res = await fetch(`http://127.0.0.1:${port}/json/version`);
      const j = await res.json();
      const targetRes = await fetch(`http://127.0.0.1:${port}/json/list`);
      const list = await targetRes.json();
      const page = list.find((t) => t.type === "page");
      if (page) return { wsUrl: page.webSocketDebuggerUrl, info: j, page };
    } catch (e) {}
    if (Date.now() - t0 > timeoutMs) throw new Error("chrome devtools not ready");
    await new Promise((r) => setTimeout(r, 250));
  }
}

export class Session {
  constructor(wsUrl) {
    this.wsUrl = wsUrl;
    this.id = 0;
    this.pending = new Map();
    this.events = new Map();
  }
  async open() {
    const self = this;
    this.ws = new WebSocket(this.wsUrl);
    this.ws.addEventListener("message", (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.id && self.pending.has(msg.id)) {
        const { resolve, reject } = self.pending.get(msg.id);
        self.pending.delete(msg.id);
        if (msg.error) reject(new Error(JSON.stringify(msg.error)));
        else resolve(msg.result);
      } else if (msg.method) {
        const hs = self.events.get(msg.method) || [];
        hs.forEach((h) => h(msg.params));
      }
    });
    await new Promise((res, rej) => {
      this.ws.addEventListener("open", res, { once: true });
      this.ws.addEventListener("error", rej, { once: true });
    });
    return this;
  }
  send(method, params = {}) {
    const id = ++this.id;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }
  on(method, handler) {
    const a = this.events.get(method) || [];
    a.push(handler);
    this.events.set(method, a);
  }
  async eval(expr) {
    const r = await this.send("Runtime.evaluate", {
      expression: expr,
      awaitPromise: true,
      returnByValue: true,
      userGesture: true,
    });
    if (r.exceptionDetails) throw new Error("eval error: " + JSON.stringify(r.exceptionDetails).slice(0, 400));
    return r.result.value;
  }
  async waitFor(expr, timeoutMs = 15000, interval = 250) {
    const t0 = Date.now();
    for (;;) {
      let v = null;
      try { v = await this.eval(expr); } catch (e) {}
      if (v) return v;
      if (Date.now() - t0 > timeoutMs) return null;
      await new Promise((r) => setTimeout(r, interval));
    }
  }
  async setViewport(width, height, dpr = 1) {
    await this.send("Emulation.setDeviceMetricsOverride", {
      width, height, deviceScaleFactor: dpr, mobile: width < 640,
    });
  }
  async goto(url, waitMs = 1200) {
    await this.send("Page.navigate", { url });
    await new Promise((r) => setTimeout(r, waitMs));
  }
  async shot(file, opts = {}) {
    const params = { format: "png", captureBeyondViewport: !!opts.full, fromSurface: true };
    if (opts.clip) params.clip = { ...opts.clip, scale: 1 };
    const r = await this.send("Page.captureScreenshot", params);
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, Buffer.from(r.data, "base64"));
    return file;
  }
  async close() {
    try { await this.send("Browser.close"); } catch (e) {}
    try { this.ws.close(); } catch (e) {}
  }
}

export async function start(opts = {}) {
  const { proc, port } = launch(opts);
  const { wsUrl } = await connect(port);
  const s = await new Session(wsUrl).open();
  await s.send("Page.enable");
  await s.send("Runtime.enable");
  s.proc = proc;
  return s;
}
