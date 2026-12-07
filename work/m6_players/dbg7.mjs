import { chromium } from "playwright";
const b = await chromium.launch({ channel: "chrome", headless: true, args: ["--autoplay-policy=no-user-gesture-required","--mute-audio"] });
for (const pg of ["dbg_shaka", "dbg_dashjs"]) {
  const p = await b.newPage();
  await p.goto("http://127.0.0.1:8123/pages/" + pg + ".html");
  for (let i = 0; i < 8; i++) {
    await p.waitForTimeout(3000);
    const st = await p.evaluate(`({t: document.querySelector('video').currentTime,
      cueCounts: Array.from(document.querySelector('video').textTracks).map(t=>t.label+'='+t.cues.length+':'+Array.from(t.cues).map(c=>Math.round(c.startTime)+'-'+Math.round(c.endTime)).join('|')),
      cues: window.cues})`);
    console.log(pg, "t=" + st.t.toFixed(1), JSON.stringify(st.cueCounts), "collected:", st.cues.length);
  }
  await p.close();
}
await b.close();
