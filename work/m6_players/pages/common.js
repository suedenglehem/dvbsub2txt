// Shared cue recorder: unique cue texts from video.textTracks + overlay DOM.
window.cues = [];
window.err = "";
function addCue(t) {
    t = (t || "").trim();
    if (t && !window.cues.includes(t)) window.cues.push(t);
}
window.addEventListener("error", (e) => { window.err += "win:" + e.message + ";"; });

function pollTextTracks() {
    const v = document.querySelector("video");
    if (!v) return;
    for (const tr of v.textTracks) {
        if (tr.mode === "disabled") continue;
        for (let i = 0; i < tr.cues.length; i++) addCue(tr.cues[i].text);
    }
}
function pollOverlays() {
    const sels = ".shaka-text-container, .shaka-text-bubble, .shaka-text-segment, .dash-caption-window, #ttml, .vjs-text-track-cue";
    document.querySelectorAll(sels).forEach((el) => addCue(el.innerText));
}
setInterval(pollTextTracks, 400);
setInterval(pollOverlays, 400);
