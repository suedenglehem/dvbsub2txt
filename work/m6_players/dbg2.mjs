import { chromium } from "playwright";
const b = await chromium.launch({ channel: "chrome", headless: true, args: ["--autoplay-policy=no-user-gesture-required","--mute-audio"] });
for (const pg of ["shaka_dash_stld", "dashjs_dash_stld"]) {
  const p = await b.newPage();
  const errs = [];
  p.on("pageerror", (e) => errs.push(String(e.message)));
  await p.goto("http://127.0.0.1:8123/pages/" + pg + ".html");
  await p.waitForTimeout(10000);
  const st = await p.evaluate(`({
      tr: window.tr, sel: window.sel, cues: window.cues, err: window.err,
      t: document.querySelector('video').currentTime,
      rs: document.querySelector('video').readyState,
      tc: (document.querySelector('.shaka-text-container')||{}).innerHTML,
      tt: Array.from(document.querySelector('video').textTracks).map(t=>t.kind+'/'+t.mode+'/'+t.language)
  })`);
  console.log(pg, JSON.stringify(st).slice(0, 400), "| pageerrors:", errs.slice(0,2));
  await p.close();
}
await b.close();
