import { chromium } from "playwright";
const b = await chromium.launch({ channel: "chrome", headless: true, args: ["--autoplay-policy=no-user-gesture-required","--mute-audio"] });
const p = await b.newPage();
await p.goto("http://127.0.0.1:8123/pages/dashjs_dash_stld.html");
await p.waitForTimeout(3000);
const r = await p.evaluate(`(() => {
  const names = [];
  let o = player;
  while (o) { for (const k of Object.getOwnPropertyNames(o)) if (!names.includes(k)) names.push(k); o = Object.getPrototypeOf(o); }
  return {version: dashjs.version, methods: names.filter(n => { try { return typeof player[n] === "function"; } catch(e){ return false; } }).sort().join(" ")};
})()`);
console.log("dashjs", r.version);
console.log(r.methods);
await b.close();
