import { chromium } from "playwright";
const b = await chromium.launch({ channel: "chrome", headless: true, args: ["--autoplay-policy=no-user-gesture-required","--mute-audio"] });
const p = await b.newPage();
p.on("pageerror", (e) => console.log("PAGEERROR:", e.message, "\nSTACK:", String(e.stack).split("\n").slice(0,6).join("\n")));
p.on("console", (m) => { if (m.type() === "error") console.log("CONSOLE:", m.text().slice(0,200)); });
await p.goto("http://127.0.0.1:8123/pages/dashjs_dash_tx3e.html");
await p.waitForTimeout(6000);
console.log(await p.evaluate(`(() => {
  const out = {typeofDashjs: typeof dashjs, hasMP: typeof (dashjs && dashjs.MediaPlayer),
               events: dashjs && dashjs.MediaPlayer && typeof dashjs.MediaPlayer.events};
  try { const mp = dashjs.MediaPlayer().create(); out.created = typeof mp;
        mp.attach(document.querySelector('video')); out.attached = true;
        mp.source('/dash_tx3e/manifest.mpd'); out.sourced = true;
  } catch (e) { out.createErr = e.message; }
  return out; })()`));
await b.close();
