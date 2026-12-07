import { chromium } from "playwright";
const b = await chromium.launch({ channel: "chrome", headless: true, args: ["--autoplay-policy=no-user-gesture-required","--mute-audio"] });
const p = await b.newPage();
await p.goto("http://127.0.0.1:8123/pages/dbg_shaka.html");
await p.waitForTimeout(4000);
const r = await p.evaluate(`(() => {
  const names = [];
  let o = window.player;
  while (o) { for (const k of Object.getOwnPropertyNames(o)) if (!names.includes(k)) names.push(k); o = Object.getPrototypeOf(o); }
  return {methods: names.filter(n => { try { return typeof player[n] === "function"; } catch(e){ return false; } }).filter(n=>/track|Track|text|Text/.test(n)).sort().join(" ")};
})()`);
console.log(r.methods);
await b.close();
