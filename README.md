# dvbsub2text — DVB-SUB bitmap → text subtitle streams

FFmpeg (9.1 tree, branch `dvbsub2text`) with the `dvbsub2text` video
subtitle filter: decodes DVB-SUB (dvb_subtitle) bitmaps, runs OCR
(ONNX Runtime, CUDA or CPU), and emits a **text** subtitle stream —
real selectable tracks (mov_text MP4, HLS WebVTT, DASH TTML, sidecar
VTT/SRT), not burn-in.

## Quick test — `test.sh`

    ./test.sh <input.ts> <output.mp4>

Runs **both engines** (PP-OCRv4 + CRNN) on an MPEG-TS file that has a
`dvb_subtitle` stream and writes, per engine:

- `<output>_ppocrv4.mp4`, `<output>_crnn.mp4` — video with the OCR'd
  subtitles **burned in** (libass), for quick eyeballing;
- `<output>_ppocrv4.vtt`, `<output>_crnn.vtt` — the sidecar text tracks.

Two steps per engine: (1) `[0:s]dvbsub2text=…[dsub]` → WebVTT sidecar
(OCR of the DVB-SUB bitmaps); (2) `-vf subtitles=<sidecar>` burns it
onto a re-encoded MP4. Cue timestamps are shifted by the
subtitle-stream/video-stream start delta (e.g. 2.54 s on UK_E4), so the
burned cues align with the video. PP-OCRv4 uses the GPU EP when a
GPU-capable ONNX Runtime + NVIDIA driver are present, CPU EP otherwise;
CRNN runs on the CPU EP.

In the **release packages** (`bin/ffmpeg` + bundled `lib/` + `models/`)
`test.sh` is fully portable — unpack anywhere and run it as-is. In the
source repo it points at the local model paths under `work/` and needs
the built FFmpeg tree + ONNX Runtime on `LD_LIBRARY_PATH`.

## Filter options

    [0:s]dvbsub2text=<options>[label]

| option | meaning |
|---|---|
| `model` | OCR model path (`*.onnx`; empty = stub passthrough) |
| `vocab` | vocab file for the ONNX backend |
| `charset` | allowed-chars file (CTC decode mask; CRNN only) |
| `cuda` | `1` = CUDA EP (needs GPU ORT build); `0` = CPU EP (default) |
| `cuda_device` | CUDA ordinal for `cuda=1` (0..15; FASTEST_FIRST, default 0) |

`cuda=1` on a CPU-only ORT build appends the CUDA EP, fails, logs a
warning and **falls back to CPU EP** (no crash). `cuda=0` needs no
GPU/CUDA/cuDNN at all — plain CPU `libonnxruntime.so` suffices; use
it for CPU-only machines, batch jobs, or to keep the GPUs free.
| `fp16` | feed fp16 input (fp16-exported models) |
| `ort_lib` | `libonnxruntime.so` path override |
| `pid` / `lang` | informational source PID / language tag |
| `stub_text` | text emitted by the stub backend (no model) |

## Engines (auto-selected from `<model>.onnx.meta.json` → `"arch"`)

| arch | engine | model / vocab used here |
|---|---|---|
| `ppocrv4` | PP-OCRv4 rec (champion, dynamic width, CTC blank at index 0) | `work/m7/onnx/ppocrv4_rec.onnx` + `work/m7/vocab_ppocrv4_en.txt` |
| `crnn` | CRNN CTC + width buckets | `work/m1/crnn_stage2en.onnx` + `work/m1/vocab.txt` (+ `charset=` mask) |
| `parseq` | PARSeq (kept for completeness) | — |

## Model files (user-supplied, not bundled in ffmpeg)

The filter fetches nothing at runtime — it loads only the local paths
given in `model=`/`vocab=`/`charset=`. For the English setup, the
files live in this repo:

- PP-OCRv4: `work/m7/onnx/ppocrv4_rec.onnx` + `work/m7/onnx/ppocrv4_rec.onnx.meta.json`
  (the `"arch"` key drives engine auto-selection) + `work/m7/vocab_ppocrv4_en.txt`
- CRNN: `work/m1/crnn_stage2en.onnx` (+ `_fp16` variant) + `work/m1/vocab.txt`
  (+ `charset=` mask; optional `<base>_w{256,512,1024}.onnx` buckets, CPU only)

Copy them to a directory and point `model=`/`vocab=` there. Other
languages: export a PP-OCRv4 rec model to ONNX (paddle2onnx), write
the `meta.json` + vocab, point `model=` at it.

CRNN width buckets (`<base>_w{256,512,1024}.onnx`) load **CPU-EP only**
(`cuda=0`): 4 CUDA sessions blow the device context, and one GPU graph
is ~5× faster than buckets. `cuda_device` ordinals are FASTEST_FIRST:
0 = first RTX 3090.

Parity (real TS, avg CER): ppocrv4 **0.0146**, crnn **0.0238**.

## Usage examples

Sidecar VTT / SRT:

    ffmpeg -i UK_E4.ts -filter_complex \
      "[0:s]dvbsub2text=model=/path/ppocrv4_rec.onnx:vocab=/path/vocab_ppocrv4_en.txt:cuda=1[dsub]" \
      -map "[dsub]" -f webvtt out.vtt

MP4 with selectable mov_text track:

    ffmpeg -i UK_E4.ts -filter_complex "[0:s]dvbsub2text=model=...:vocab=...:cuda=1[dsub]" \
      -map 0:v -map 0:a:0 -map "[dsub]" \
      -c:v copy -c:a copy -c:s mov_text -metadata:s:s:0 language=eng out.mp4

HLS with WebVTT subtitle rendition (hls.js + Shaka verified):

    ffmpeg -i UK_E4.ts -filter_complex "[0:s]dvbsub2text=model=...:vocab=...:cuda=1[dsub]" \
      -map 0:v -map 0:a:0 -map "[dsub]" \
      -c:v libx264 -preset ultrafast -b:v 1500k -c:a aac -b:a 128k \
      -c:s webvtt -f hls -hls_time 4 -hls_list_size 0 \
      -var_stream_map "v:0,a:0,s:0,name:prog,sname:sub,sgroup:subs" \
      -master_pl_name master.m3u8 out/%v.m3u8

DASH with TTML (`stpp`) text AdaptationSet (Shaka + dash.js verified):

    ffmpeg -t 13 -i UK_E4.ts -filter_complex "[0:s]dvbsub2text=model=...:vocab=...:cuda=1[dsub]" \
      -map 0:v -map 0:a:0 -map "[dsub]" \
      -c:v libx264 -preset ultrafast -b:v 1500k -c:a aac -b:a 128k \
      -metadata:s:s:0 language=eng -c:s ttml -shortest \
      -f dash -seg_duration 4 -use_timeline 0 -use_template 0 out/manifest.mpd

DASH notes:
- The filter's subtitle stream ignores `-t` (it outruns video/audio
  EOF); use `-shortest` so muxing stops at the video end, and set `-t`
  a hair past the last cue window (e.g. `-t 13` for cues ending
  12.855) so the final cue chunk is flushed. Plain `-t 12` without
  `-shortest` floods the text stream with ~141 segments per slice and
  stalls Shaka. `-t 12 -shortest` is also wrong: the final cue window
  (9.855–12.855) closes past the stop, so its chunk is lost (1 cue
  rendered).
- `-c:s mov_text` DASH (`tx3e`) plays video in Shaka/dash.js with
  **zero cues** — tx3e is ffmpeg-pipeline-only, do not ship it for
  players. TTML `stpp` is the player-verified DASH text path.

## Full command examples

CRNN engine, transcode to MP4 (mov_text) from a **UDP multicast
MPEG-TS** input — CPU EP (`cuda=0`), where the width buckets apply:

    ffmpeg -i "udp://@239.255.0.1:1234?fifo_size=1000000&overrun_nonfatal=1&timeout=10000000" \
      -filter_complex "[0:s]dvbsub2text=\
        model=/opt/dvbsub2/crnn_stage2en.onnx:\
        vocab=/opt/dvbsub2/vocab.txt:\
        charset=/opt/dvbsub2/charset_eng.txt:\
        cuda=0[dsub]" \
      -map 0:v -map 0:a:0 -map "[dsub]" \
      -c:v copy -c:a copy -c:s mov_text \
      -f mp4 out.mp4

PP-OCRv4 engine, transcode from a local **MPEG-TS file** — CUDA EP
(`cuda=1`, FASTEST_FIRST ordinal 0 = first RTX 3090):

    ffmpeg -i /path/UK_E4.ts \
      -filter_complex "[0:s]dvbsub2text=\
        model=/opt/dvbsub2/ppocrv4_rec.onnx:\
        vocab=/opt/dvbsub2/vocab_ppocrv4_en.txt:\
        cuda=1:cuda_device=0[dsub]" \
      -map 0:v -map 0:a:0 -map "[dsub]" \
      -c:v copy -c:a copy -c:s mov_text \
      -f mp4 out.mp4

Notes: `-map 0:v -map 0:a:0` keeps the original video/audio streams
(`-c copy`), and `-map "[dsub]"` adds the new text stream; the model's
`<model>.onnx.meta.json` must sit next to the `.onnx` file. For a
sidecar file instead of MP4: drop `-map 0:v -map 0:a:0 -c:v copy
-c:a copy` and use `-map "[dsub]" -f webvtt out.vtt`.

## Player matrix (validated 2026-12-07, both engines, identical)

hls.js + HLS 3/3 · Shaka + HLS 3/3 · Shaka + DASH TTML 3/3 ·
dash.js + DASH TTML 3/3 · Shaka/dash.js + tx3e 0 (documented).
Harness: `work/m6_players/run.mjs` (Playwright + headless Chrome),
results `work/m6_players/results_*.json`.
