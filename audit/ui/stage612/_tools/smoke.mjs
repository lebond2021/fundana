import { start } from "./cdp.mjs";
const s = await start({ userDataDir: "C:/Users/nick/Documents/fund/fund/audit/ui/stage612/_tools/profile-smoke" });
try {
  await s.setViewport(1440, 900);
  await s.goto("http://127.0.0.1:8091/#/overview", 4000);
  await s.waitFor("document.querySelector('#main h1, #main .hero, #main .err') !== null", 15000);
  const info = await s.eval("JSON.stringify({title: document.title, hash: location.hash, h1: (document.querySelector('#main h1')||{}).innerText, err: (document.querySelector('#main .err')||{}).innerText, len: document.querySelector('#main').innerText.length, foot: (document.querySelector('#foot-ver')||{}).innerText})");
  console.log("INFO", info);
  await s.shot("C:/Users/nick/Documents/fund/fund/audit/ui/stage612/_tools/smoke.png");
  const h = await s.eval("JSON.stringify({sh: document.documentElement.scrollHeight, iw: innerWidth, ih: innerHeight})");
  console.log("DIM", h);
} finally {
  await s.close();
}
