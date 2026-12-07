// Headless player validation: loads each test page in Chrome, collects cue
// texts the player rendered, writes results.json.
import { chromium } from "playwright";
import { writeFileSync } from "fs";

const PAGES = [
    "hlsjs_hls",
    "shaka_hls",
    "shaka_dash_tx3e",
    "shaka_dash_stld",
    "dashjs_dash_tx3e",
    "dashjs_dash_stld",
];
const BASE = "http://127.0.0.1:8123/pages/";
const EXPECT = [
    "OK, Jimmy Figgis.",
    "Where the hell are you?",
    "Oh, Larry.",
];

const results = {};
const browser = await chromium.launch({
    channel: "chrome",
    headless: true,
    args: ["--autoplay-policy=no-user-gesture-required", "--mute-audio"],
});
for (const p of PAGES) {
    const page = await browser.newPage();
    const consoleErrors = [];
    page.on("pageerror", (e) => consoleErrors.push(String(e.message)));
    try {
        await page.goto(BASE + p + ".html", { waitUntil: "load", timeout: 20000 });
        // user-gesture fallback for autoplay
        await page.click("video", { timeout: 3000 }).catch(() => {});
        // give the player time to buffer + render cues
        for (let i = 0; i < 12; i++) {
            const n = await page.evaluate("window.cues.length");
            if (n >= 3) break;
            await page.waitForTimeout(5000);
        }
        const out = await page.evaluate("({cues: window.cues, err: window.err, t: document.querySelector('video').currentTime})");
        const hits = EXPECT.filter((e) => out.cues.some((c) => c.includes(e)));
        results[p] = { cues: out.cues, err: out.err, console: consoleErrors.slice(0, 3), currentTime: out.t, expectedHits: hits.length };
        console.log(p, "=>", out.cues.length, "cues, hits", hits.length + "/3", out.err ? "ERR=" + out.err : "");
    } catch (e) {
        results[p] = { fatal: String(e.message).slice(0, 200), console: consoleErrors.slice(0, 3) };
        console.log(p, "=> FATAL", e.message.slice(0, 120));
    }
    await page.close();
}
await browser.close();
writeFileSync("results.json", JSON.stringify(results, null, 1));
console.log("wrote results.json");
