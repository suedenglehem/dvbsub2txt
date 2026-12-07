import { chromium } from "playwright";
const b = await chromium.launch({ channel: "chrome", headless: true, args: ["--autoplay-policy=no-user-gesture-required","--mute-audio"] });
for (const pg of ["dbg_shaka", "dbg_dashjs"]) {
  const p = await b.newPage();
  const errs = [];
  p.on("pageerror", (e) => errs.push(String(e.message).slice(0,150)));
  await p.goto("http://127.0.0.1:8123/pages/" + pg + ".html");
  await p.waitForTimeout(12000);
  const st = await p.evaluate(`({evts: window.evts, tr: window.tr, steps: window.steps, eventKeys: window.eventKeys, cues: window.cues, err: window.err,
      t: document.querySelector('video').currentTime, rs: document.querySelector('video').readyState,
      tc: (document.querySelector('.shaka-text-container')||{}).innerHTML,
      tt: Array.from(document.querySelector('video').textTracks).map(t=>t.kind+'/'+t.mode+'/'+t.language)})`);
  console.log("==", pg, JSON.stringify(st).slice(0, 600), "| pageerrs:", errs);
  await p.close();
}
await b.close();
