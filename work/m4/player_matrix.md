# M4 player compatibility matrix (PRD 6.2)

Status of the 9.1-tree packaging paths as built (2026-12-05).
Legend: ✅ = expected supported; ⚠ = support exists but profile/version
details must be **validated in the real player before shipping claims**;
❌ = not supported. Do not promote a row to ✅ here without a playback test.

## HLS (WebVTT renditions, `sgroup:subs`)

| Player | WebVTT in HLS | Notes |
|---|---|---|
| hls.js 1.7.4 | ✅ **PLAYBACK-VERIFIED 2026-12-05** | headless Chrome: 3/3 cues rendered from `master.m3u8` (`work/m6_players`) |
| Safari (AVPlayer/AVFoundation) | ✅ | native HLS subtitle support — NOT testable on this Linux box |
| video.js (hls.js tech) | ✅ | via hls.js (inherits the verified hls.js result) |
| Shaka 5.3.7 (HLS) | ✅ **PLAYBACK-VERIFIED 2026-12-05** | 3/3 cues; needs `getTextTracks`+`selectTextTrack` after `load()` (Shaka 5 API; `getTracks`/`selectTrack` removed) |
| ExoPlayer (HLS) | ✅ | WebVTT in HLS supported — NOT testable on this box |
| VLC (network HLS) | ⚠ | HLS demuxer subtitle support varies by build — not tested |

Verified output: `master.m3u8` carries `#EXT-X-MEDIA:TYPE=SUBTITLES,
GROUP-ID="subs",NAME="sub",DEFAULT=YES,URI="prog_vtt.m3u8"` and the variant
playlist carries `SUBTITLES="subs"`; cues in `prog*.vtt` are real captions.

## DASH (text AdaptationSet)

Built paths: `contentType="text"`, `mimeType="application/mp4"`, lang
tag from `-metadata`; codec string follows the `-c:s` choice —
`tx3e` for mov_text, `stpp` for `-c:s ttml` (DASH-IF spelling;
dashenc 605c425d8a).

| Player | tx3g-in-fMP4 (`tx3e`) | wvtt-in-fMP4 | TTML (`stpp`) |
|---|---|---|---|
| dash.js 5.3.0 | ❌ **VERIFIED 2026-12-05** (video plays, zero cues) | ✅ (DASH-IF text profile; not tested) | ✅ **PLAYBACK-VERIFIED 2026-12-05** (3/3 cues, `CAPTION_RENDERED` ×3) |
| Shaka 5.3.7 | ❌ **VERIFIED 2026-12-05** (codec regexes are `vtt/wvtt/stpp` only — `tx3e` AdaptationSet silently dropped) | ✅ (not tested) | ✅ **PLAYBACK-VERIFIED 2026-12-05** (3/3 cues) |
| ExoPlayer | ⚠ (validate) | ✅ | ✅ |
| ffmpeg/ffprobe | ✅ (reads stream 2 as subtitle) | n/a | n/a |
| browsers MSE direct | ❌ (tx3g not MSE-registered) | ⚠ | ⚠ |

**Key PRD-6.2 statement — now empirically confirmed:** do NOT ship
`tx3e` DASH for player consumption. Shaka and dash.js both play the
video and silently ignore the tx3e text AdaptationSet. The DASH-IF
text profile (`wvtt`, TTML `stpp`) is the supported path; TTML `stpp`
is our working, player-verified DASH text output. Our tx3e output
remains valid for ffmpeg/ffprobe pipelines only.

## TTML/IMSC path (PRD 6.2 bullet 3) — IMPLEMENTED + mux-validated 2026-12-05

Enabled with `-c:s ttml` on the dvbsub2text filter output:

- Sidecar `.ttml`: valid IMSC document (default ASS header synthesized in
  `ttmlenc` init — filter-fed streams have no source-decoder header).
  Full-file UK_E4: **331 cues, parity with the webvtt/mov_text baseline**.
- MP4: movenc writes the TTML track (`stpp` handler); `ffprobe` lists
  `stream,2,subtitle,stpp`.
- DASH: dashenc emits `codecs="stpp"`, `contentType="text"`,
  `mimeType="application/mp4"`; ffprobe reads the subtitle stream,
  and **Shaka + dash.js render all cues** (see matrix rows).
  Required fix, commit 605c425d8a: `movenc_ttml` zero-length fragment
  window (video track `end_pts` lags the subtitle packet that
  triggers the flush → cues clipped to `begin == end` and delayed a
  fragment; now falls back to the dynamic window). The earlier
  `stld` codec string (1cb3954fd3) was replaced by `stpp`: Shaka's
  text codec whitelist is `vtt/wvtt/stpp` and drops `stld` silently.

`stpp` is the DASH-IF text-profile codec string for TTML-in-ISOBMFF
(`stld` is the DVB-profile spelling); the in-fragment track handler
is also `stpp`.

Gotcha (pre-existing dash demuxer behavior, not TTML-specific): ffprobe
on a **relative** manifest path in a subdirectory joins the base URL
twice (`dash/dash/init-...`) and fails; run from inside the segment
directory or pass an absolute path.

## Playback validation — DONE 2026-12-05 for web players (`work/m6_players/`)

Harness: Playwright 1.65 + system Chrome (headless), local npm libs
(hls.js 1.7.4, shaka-player 5.3.7, dashjs 5.3.0), media served over
HTTP; success = rendered cue texts match the ground-truth opening
cues ("OK, Jimmy Figgis." / "Where the hell are you?" / "Oh, Larry.").
`node run.mjs` → `results.json`.

- hls.js + HLS master: 3/3 cues ✅
- Shaka + HLS master: 3/3 cues ✅
- Shaka + DASH TTML (stpp): 3/3 cues ✅
- dash.js + DASH TTML (stpp): 3/3 cues ✅
- Shaka/dash.js + DASH tx3e: 0 cues ✅ documented as unsupported

## Remaining TODO (device players, not testable on this box)

- Safari (AVPlayer) HLS subtitle selection; ExoPlayer HLS + DASH TTML;
  VLC network HLS. Needs a Mac/Android/TV environment.
