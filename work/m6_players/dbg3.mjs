import { chromium } from "playwright";
const b = await chromium.launch({ channel: "chrome", headless: true });
const p = await b.newPage();
await p.goto("about:blank");
const info = await p.addScriptTag({ url: "http://127.0.0.1:8123/node_modules/dashjs/dist/modern/umd/dash.all.min.js" }).then(()=>1);
const r = await p.evaluate(`(() => {
  const mp = dashjs.MediaPlayer().create();
  const names = [];
  let o = mp;
  while (o) { for (const k of Object.getOwnPropertyNames(o)) if (!names.includes(k)) names.push(k); o = Object.getPrototypeOf(o); }
  return {version: dashjs.version, methods: names.filter(n => typeof mp[n] === "function").sort()};
})()`);
console.log(JSON.stringify(r, null, 1));
await b.close();
