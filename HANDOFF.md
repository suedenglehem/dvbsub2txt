# HANDOFF — dvbsub2 (DVB-SUB → text subtitles for FFmpeg)

## Current goal
Implement the PRD (`prd/dvbsubs_to_text_ffmpeg_prd.md`): FFmpeg-integrated
DVB-SUB bitmap → text subtitle transcoder (real selectable subtitle streams:
mov_text MP4, HLS WebVTT, DASH text AdaptationSets, VTT/SRT sidecars).
**Scope: English subtitles first** (user, 2026-12-05: "we will try to work only
on english subs first"). Other languages deferred.

## Key environment pointers (user-specified)
- FFmpeg source tree: `/dd2/andrei/ffmpeg-docker/ffmpeg-src` — the **9.1 tree**
  (user's terminology; RELEASE file prints 9.0.2, but always call it the 9.1 tree).
  DO NOT wander into `/dd2/andrei/OLD`.
- Running sibling project (RCNN/CRNN track): `/dd2/andrei/dvbsub`.
  Read its `HANDOFF.md` — it is the reference for dataset/training/extract tools.
- English real corpus (all have dvb_subtitle PIDs, no PMT lang tags):
  `/dd2/andrei/dvbsub/samples/ts/`: `1.ts`, `2.ts`, `BBCParliament.ts`, `UK_E4.ts`;
  `samples/ts/tsduck/482000000.ts` (12 eng streams, uk482).
  Ground truth: `/dd2/andrei/dvbsub/samples/real/gt_{u1,u2,uk_e4,bbcparl,uk482}*.tsv`.

## State inherited from /dd2/andrei/dvbsub (English track, 2026-12-05)
- The 9.1 tree has UNCOMMITTED subtitle plumbing: `libavfilter/vf_dvbsub2text.c`
  (SUBTITLE→SUBTITLE filter, emits SUBTITLE_ASS text rect, `dvbsub_ocr()` seam =
  stub), buffersrc/buffersink subtitle paths, fftools ffmpeg_filter.c /
  ffmpeg_mux_init.c / ffmpeg_enc.c patches (subtitle streams in filtergraph).
  Built binary `ffmpeg-src/ffmpeg` (n9.0.2, shared) currently does NOT list the
  filter → rebuild needed.
- Spike verified: dvbsubenc round-trip (RLE preserves palette indices → training
  reads .idx blobs); `tools/make_dvbsub_ts.c`, `tools/extract_dvbsub.c`
  (per-rect .idx/.pal dumps + events.jsonl).
- English CRNN models: `runs/crnn_stage1.pt` (synthetic CER 0.065),
  `runs/crnn_stage2en.pt` (HELD-OUT real CER avg 0.042),
  `runs/crnn_stage3en.pt` training in progress (pid 1217345, runs/stage3en.log).
- Real domain gap solved via domain adaptation (375→597 verified real lines).
- Known residual errors: dropped apostrophes, thin-letter confusions.

## Decisions
- English-only first: English vocab, English corpus, English held-out CER gate.
  (dvbsub HANDOFF: "concentrate on english, forget other languages".)
- Reuse the 9.1 tree subtitle plumbing as the FFmpeg integration boundary
  (filter emits text rects → real subtitle streams via patched fftools mux path).
  PRD constraint honored: NOT a burn-in video filter.
  (User 2026-12-05: reuse filter path; not companion packager, not CLI patch.)
- Baseline OCR = existing English CRNN via ONNX Runtime; PRD mandates benchmarking
  PARSeq/SVTRv2/ViTSTR against it before locking the model.

## Phased plan (PRD §18, English-scoped) — see task list M0..M4
- M0 Phase 0: real subtitle streams spike (mov_text MP4 + HLS VTT) in the 9.1 tree.
- M1 Phase 1: English OCR via ONNX Runtime in `dvbsub_ocr()` seam; timeline engine;
  WebVTT/SRT/mov_text outputs.
- M2 Phase 2: PARSeq ViT English benchmark vs CRNN baseline.
- M3 Phase 3: CUDA preprocessing + TensorRT FP16 + scheduler/cache.
- M4 Phase 4: HLS/DASH packaging + player matrix.

## M0 COMPLETE (2026-12-05) — Phase-0 spike verified, all in the 9.1 tree
Stub `dvbsub2text` on real English TS (UK_E4.ts, dvb_subtitle stream 3):
- MP4: video copy + mp2 audio + **mov_text (tx3g) track, 6 KiB muxed**, ffprobe-validated.
- mov_text → **webvtt** sidecar transcode: 331 cues, clean timings, markup stripped
  (`work/m0/m0_check2.vtt`).
- mov_text → **srt** sidecar: works (`work/m0/m0_check.srt`).
- **HLS**: video(h264)+audio(aac)+WebVTT rendition; master.m3u8 declares
  `TYPE=SUBTITLES,GROUP-ID="subs"` + `SUBTITLES="subs"` on the variant; per-segment
  .vtt files with cues (`work/m0/hls/`).
  HLS subtitle rendition REQUIRES a video variant: use
  `-var_stream_map "v:0,a:0,s:0,sgroup:subs"`. Subtitle-only HLS output is rejected
  by hlsenc ("No streams to mux were specified").

## M1 sidecar transcode FIXED (2026-12-05) — mov_text→webvtt/srt works
Root cause of the 0-bytes/hang: for a sink-terminated simple graph,
`avfilter_graph_parse2` returns `outputs == NULL`, so `configure_output_filter`
never ran and `ofilter->filter` stayed NULL → segfault in
`av_buffersink_get_format` (ffmpeg's SIGSEGV handler turned the crash into a
silent hang). Fix in `configure_filtergraph`: when `outputs` is NULL, synthesize
the output entry from the graph's own sink (nb_outputs==0 && nb_inputs==1);
`configure_output_subtitle_filter` then reuses that sink (tb_out=AV_TIME_BASE_Q).
Verified: real1_mp4.mp4 → real1_side.vtt (331 cues, CER 0.0578 vs gt_uk_e4) and
→ real1_side.srt (662 cues; `<font size="20">` markup present in SRT exactly as
in the known-good m0 baseline — not a regression). TS→MP4→webvtt full-chain
regression re-verified with the clean binary (real2_mp4.mp4, CER 0.0578).

## fftools patches applied (all UNCOMMITTED in ffmpeg-src)
- `fftools/ffmpeg_enc.c`: minimal ASS subtitle_header injected for filter-fed
  WEBVTT/MOV_TEXT/SRT/SUBRIP/TEXT encoders.
- `fftools/ffmpeg_filter.c`: subtitle inputs link directly to sbuffer (no trim —
  video/audio-only); `fg_create` accepts sink-terminated simple graphs (sbuffersink
  = output); `configure_filtergraph` synthesizes the outputs list from the graph's
  own sink when `graph_parse` returns none (the transcode fix);
  `configure_output_subtitle_filter` reuses the graph sink; `describe_filter_link`
  guards NULL pads (sinks).
- `fftools/ffmpeg_mux_init.c`: ost_get_filters defaults subtitle output to
  `sbuffersink`.
- `configure`: sbuffer/sbuffersink added to the hardcoded filter_list append list
  (`vsrc_sbuffer vsink_sbuffer`), so filter_list.c regenerates.

## M1 COMPLETE (2026-12-05) — real OCR in the filter, English
- ONNX export: `work/m1/export_crnn_onnx.py` → `crnn_stage2en.onnx` (opset 17,
  dynamic H/W; AdaptiveAvgPool2d(1,None) swapped to mean-over-H for export).
  `crnn_stage2en.onnx.meta.json` carries {vocab, img_h}; `vocab.txt` = 73 codepoints.
- `vf_dvbsub2text.c` OCR seam: ONNX Runtime C API v32 via dlopen (`ort_lib` option,
  NuGet `libonnxruntime.so`), preprocessing = pal→Rec601 luma (nb_colors), tight
  bbox pad 4, bilinear align_corners=False, W=48·w/h floored to 4 +4 pad,
  (x-0.5)/0.5, CTC greedy decode → text rect.
- CER 0.0578 on UK_E4.ts vs gt_uk_e4.tsv (model's known real CER 0.042-0.049;
  residual = known apostrophe/thin-letter errors) — `work/m1/score_vtt.py`.
- Outputs verified: TS→MP4 mov_text (335 frames), MP4→webvtt (331 cues),
  MP4→srt, **direct TS→webvtt/srt sidecars** (no MP4 round-trip; 5 min content
  in 100 s wall on CPU-ORT), HLS WebVTT rendition with real cues
  (`work/m1/hls2/`: 226 .vtt segments, master declares SUBTITLES="subs").
- Direct TS→srt = 662 cues identical to MP4 round-trip (OCR runs per rect in the
  filter; ~150 ms/rect CPU).

## M1b timeline engine (in vf_dvbsub2text.c, per-PID filter instance)
**Final-event selection (rolling dedup)** — the key semantics discovered from
the sibling project (`/dd2/andrei/dvbsub/HANDOFF.md`: "Real BBC subtitles update
word-by-word → production needs dedup/final-event selection"; reference rule in
`/tmp/ws.py`): real broadcast DVB-SUB streams (u1/u2/BBCParliament) are
PROGRESSIVE — the composition is re-sent extended word-by-word. The ground
truth keeps only the composition that is NOT a prefix-continuation of the next
(`k = max(4, len(text)-3)` leading chars). 2.ts: 326 compositions → 45 gt
events. The first engine (emit-every-packet) emitted 322 partial cues, CER
0.3977 vs gt_u2; the engine must select final events.

Implemented in `vf_dvbsub2text.c`:
- `is_continuation(prev, cur)`: prefix rule, max(4, len-3) leading chars,
  strict truncated-prefix comparison (mirrors ws.py).
- **Pending buffer**: each composition becomes `pending_text`/`pending_pts`;
  continuation → replace pending (cue extends, pts = latest packet);
  divergence → flush pending as the FINAL cue (pts = its packet pts), new
  pending starts.
- **Clear events** (num_rects==0 / empty text) → flush pending.
- **EOF flush**: `activate()` callback added (FFFilter.activate takes
  AVFilterContext* in the 9.1 tree; EOF arrives as link status, NOT a frame) —
  acknowledges input status, flushes pending, forwards status to output.
  Without this the last caption of a stream is lost.
- **Discontinuity guard**: PTS backwards → flush live caption, reset state.
- Source timing preserved (cue pts = packet pts; OCR time never used).
- Line order = decoder rect order (matches ground-truth convention). Verified:
  sorting by (y,x) swapped 160/331 multi-line events vs gt → CER 0.54; reverted.
  Keep the decoder order.

### M1b livelock FIXED (2026-12-05) — engine runs to EOF, exit 0
The engine + buffersink graph hung (100% CPU, no output) on first runs. Three
stacked livelock causes, all in the subtitle filter path (built & verified in
8 clean `make -j8` builds):
1. **Custom activate returned 0 on idle** → `ff_filter_graph_run_once` re-activated
   the filter forever (27.9M spins). Fix: return `FFERROR_NOT_READY` when nothing
   was consumed and nothing is wanted (`ff_filter_activate` converts NOT_READY→0).
2. **sbuffer had no activate** → it never signaled EOF. Added `activate_subtitle`
   in `buffersrc.c` mirroring `buffer`'s: on empty queue set outlink status
   `AVERROR_EOF` with `c->last_pts`, bump `nb_failed_requests`, return
   `FFERROR_BUFFERSRC_EMPTY`. Registered on `ff_vsrc_sbuffer`.
3. **Missing `filter_unblock()` equivalent** → generic activate clears
   `frame_blocked_in` on all outputs at the end; our custom activate didn't, so
   `avfilter_graph_request_oldest` re-requested the filter forever (fw=1,
   queued=0, 1.1M spins). Fix: custom `activate()` now mirrors
   `filter_activate_default`: request only when `frame_wanted_out &&
   !frame_blocked_in`; at the end clear `frame_blocked_in` on all outputs;
   return `FFERROR_NOT_READY` if nothing actionable.

Verified: UK_E4 direct TS→webvtt EXIT=0, 331 cues, CER 0.0578 = baseline.
2.ts: 317 cues, CER 0.3523 — faithful to the reference worksheet semantics
(gt_u2.tsv = 45 SAMPLED worksheet rows via sheet.py `--n 45`, not "45 finals
of 326 compositions"; CER reflects OCR quality + windowed 2-line structure,
rule `k=max(4,len-3)` marks ~every composition final on windowed streams).
All instrumentation (FGLOOP/REQ_OLDEST/activate logs) removed before final build.

### M1b regression results (2026-12-05, clean engine build)
Direct TS→webvtt sidecars (engine, CRNN stage2en ONNX):
- UK_E4.ts [0:3]: 331 cues, CER **0.0578** = M1 baseline.
- 1.ts [0:3]: 793 cues, CER 0.1489 vs gt_u1 (44 sampled; windowed multi-line stream).
- 2.ts [0:3]: 317 cues, CER 0.3523 vs gt_u2 (45 sampled; windowed 2-line stream).
- srt (UK_E4): 662 cues = baseline. mov_text MP4 (UK_E4): exit 0, 17,734 B.
- BBCParliament.ts: subtitle is **stream [0:2]** (not [0:3] — 0:3 is an unknown
  teletext-ish stream → exit 234). Re-run with [0:2]: 1694 cues, CER **0.0740**
  vs gt_bbcparl. Per-file stream index must be probed; do not hardcode [0:3].

## M2 setup (2026-12-05) — PARSeq fine-tune RUNNING
- `.venv-parseq` rebuilt (was broken: no pip); torch **2.14.1+cu130** +
  lightning/hydra/timm/lmdb/fvcore/iopath installed.
- `work/m2/make_lmdb.py`: manifest (.idx/.pal) → luma → tight bbox crop →
  grayscale PNG → parseq LMDB (`num-samples`/`image-%09d`/`label-%09d`).
  Multi-line labels joined with space (parseq labels are single-line);
  sibling-relative manifest paths resolved to `/dd2/andrei/dvbsub/`.
- LMDBs: `work/m2/data/train/subs` = 17,856 (14,856 synthetic eng2 + 3,000
  = real 375×8); `work/m2/data/val/syn` = 1,000 (eng2 tail).
- Charset: `configs/charset/eng96.yaml` = 94_full + `£–` (vocab extras).
  train.py patched: local `.pt` pretrained path loads **strict=False**
  (94→96 head freshly initialized), `import os` added.
- Pretrained: `work/m2/weights/parseq-bb5792a6.pt` (91 MB, GitHub release
  v1.0.0, valid torch zip; md5 78b773b6... — 8-char hub prefix differs, loading
  locally skips hub hash check).
- Launch: `work/m2/train.sh` — GPU-lock protocol embedded (waits on sibling
  lock, claims `/dd2/andrei/dvbsub2/.gpulock`, releases on exit),
  `trainer.devices=2` (both 3090s), batch 128/GPU, 30 epochs, lr 1e-4,
  max_label_length 48, remove_whitespace=false.
  **RUNNING 2026-12-05 ~06:20** — log `work/m2/train.log`; lock claimed.
  Deps gotchas hit & fixed: `nltk`, `imgaug`+`opencv-python-headless`+`shapely`,
  and **numpy must be pinned 1.26.4** (imgaug 0.4 breaks on numpy 2;
  scipy==1.13.1, opencv==4.10.0.84 for numpy-1.26 compat).
  30-epoch pass completed (train loss 4.53→2.15, val_loss 3.33,
  val_accuracy 0.0 — fresh 96-char head needs more steps).
  **RESUMING** from `outputs/parseq/2026-12-05_07-12-11/checkpoints/last.ckpt`
  to 200 epochs. Full `ckpt_path=` resume CRASHES: the ckpt's OneCycleLR has
  total_steps=2100 (30-epoch run) → `ValueError: Tried to step 2101 times`.
  Solution: weights-only init — train.py local-file branch loads
  `state_dict` from `.ckpt` (strip `model.` prefix, shape-filter, strict=False)
  as `pretrained=...last.ckpt`, NO ckpt_path (fresh scheduler, 14k steps).
  Log `train3.log`, ~13 s/epoch ≈ 43 min. train.sh trap works (no exec;
  lock released on exit — verified).
- Eval plan: `eval_parseq.py` on real held-out tiles (samples/real/*/evt*_r*.idx)
  vs `gt_*_ho*.tsv`, `\N`→space normalization; compare vs CRNN held-out CER
  (stage2en avg 0.042).
- `eval_crnn.py` = same tiles/scoring, CRNN model (apples-to-apples). Pipeline
  notes (2026-12-05): tiles are flat per-rect `.idx` → reshape (h,w) from
  events.jsonl `rb` w/h; `luma_to_tensor` returns (1,H,W), batch via collate
  width-padding (black=-1.0). Scoring = **engine pending-buffer semantics**
  (continuation→replace, divergence→flush at pending pts) + pts-match with
  **offset 0** (gt pts ARE packet pts; the old offset-from-first-pair heuristic
  misaligns tile streams by the first caption's progression). Verified CRNN
  baseline on tiles (2026-12-05, `crnn_stage2en.pt`, ho tsvs, 30/30 matched
  each): UK_E4 **0.0599**, u1 **0.0634**, u2 **0.0512**, BBCParliament
  **0.0376** — avg **0.0530**.
- PARSeq 200-epoch run (epoch=199 ckpt, val_acc 41.6% plateau) on same tiles:
  UK_E4 **0.804**, u1 **0.658**, u2 **0.514**, BBCParliament **0.709** —
  UNDERFIT, far behind CRNN. Fresh 96-char head + 14k steps not enough.
  **CONTINUATION RUNNING** (`train_cont.sh`, 400 epochs, weights-init from
  epoch=199 ckpt): DDP (devices=2) was **OOM-killed** twice — `strata-host`
  pid 1233702 holds 84 GB host RAM + sibling on GPU1; fallback
  **devices=1 on GPU 0** (log `train_cont.log`, ~86 min). Hydra gotcha:
  ckpt filenames with `=` need quoted `pretrained='…'` override.
- ONNX export path VERIFIED: `export_parseq_onnx.py <ckpt> <out.onnx>` →
  (B,3,32,128)→(B,49,97) logits, opset 17, `dynamo=False` (legacy exporter;
  onnxscript/dynamo path needs ml_dtypes≥0.5 = numpy 2, clash with imgaug pin).
  Export needs a **temp numpy flip** (`pip install numpy==2.5.5 ml_dtypes==0.5.4`
  → export → re-pin `numpy==1.26.4 ml_dtypes==0.4.1 opencv-python-headless==4.10.0.84`).
  Meta `*.onnx.meta.json` carries `head_tokens` = 97-list: idx0 `[E]` (stop),
  idx1..96 = charset chars (head skips <bos>,<pad>; itos = EOS+charset+BOS+PAD).
  `parseq_ep199.onnx` (93 MB) exists as the path-proof; winner ckpt re-exports.
- Gotchas fixed in eval_parseq.py: docstring needs r"" (`\N` escape),
  ckpt state_dict keys are system-relative (`model.*`, do NOT strip),
  parseq encoder needs **RGB** (convert("RGB")), inference =
  `model(x)` → logits → `tokenizer.decode(softmax)`; `model.decode` is the
  transformer-decoder API, not CTC.
- Filter parseq seam **FIXED + smoke-tested** (2026-12-05): UK_E4.ts via
  `dvbsub2text=model=parseq_ep199.onnx` → 331 cues, CER 2.08 (ep199 is
  underfit; seam wiring verified, quality verdict awaits 400-ep winner).
  Bugs fixed: (1) head_tokens JSON parse ignored `\"` escapes — charset
  contains `"`, so `"\""` yielded 98 token pairs vs 97 logits classes
  (`ort parseq logits C=97 class=98` → EINVAL, cues=0); parse loop now
  decodes backslash escapes. (2) meta json must be written
  `ensure_ascii=False` (£/– were `\uXXXX` = 6-char literal tokens).
  Export script updated accordingly. (3) Run() input name was hardcoded
  "image" — `crnn_stage2en.onnx` names its input "input" → CRNN path got
  `ort Run: Invalid input name` EINVAL. Filter now reads the graph input
  name from the session (`CreateAllocator`+`SessionGetInputName`) and uses
  it in both Run sites. Verified: CRNN 331 cues CER 0.0559 (baseline
  green), parseq ep199 331 cues CER 2.08 (underfit, seam wiring OK).

## M4 HLS + DASH packaging VERIFIED (2026-12-05) — 20 s smoke green, both
- **HLS**: master.m3u8 has `#EXT-X-MEDIA:TYPE=SUBTITLES,GROUP-ID="subs",
  NAME="sub",DEFAULT=YES,URI="prog_vtt.m3u8"` + variant `SUBTITLES="subs"`;
  VTT segments carry real cues ("OK, Jimmy Figgis."). Gotchas:
  var_stream_map separator is `:` (`v:0,a:0,s:0,name:prog,sname:sub,
  sgroup:subs` — NOT `=`); subtitle rendition appears in master only when
  the variant carries `sgroup`; **UK_E4 has TWO audio streams** → must use
  `-map 0:a:0` (second = visual-impaired mono; any unmapped output stream
  makes hls_write_packet fail "Unable to find mapping variant stream"/ENOMEM).
- **DASH**: dashenc.c had zero subtitle handling (labeled audio). Patched:
  (1) `contentType` ternary → `"text"` for subtitles; (2) Representation
  subtitle branch → `mimeType="application/mp4"` + codecs; (3) codec-string
  fallback when ff_make_codec_str (RFC 6381) returns empty →
  `"tx3e"` (mov_text/tx3g) / `"wvtt"` (webvtt). Result:
  `<AdaptationSet id="2" contentType="text" lang="eng">` +
  `<Representation id="2" mimeType="application/mp4" codecs="tx3e">`;
  ffprobe reads subtitle stream 2 from manifest.mpd.
  webvtt is NOT mp4-muxable → use `-c:s mov_text` for DASH.
  **Player matrix (PRD 6.2): do NOT claim universal WebVTT-in-DASH;
  tx3g-in-fMP4 is not universally supported — document per-player
  support.** Matrix written: `work/m4/player_matrix.md` (rows marked
  validate-in-real-player; TTML/stld path not implemented).
- Debug instrumentation from HLS diagnosis **removed** (hlsenc.c ×2 dumps,
  ffmpeg_mux.c MUX-DBG, ffmpeg_mux_init.c SCH-DBG); rebuilt `-j8`;
  HLS + DASH smoke re-run green, no debug lines.
- **FULL-LENGTH regression green** (2026-12-05, whole 900 s UK_E4.ts):
  HLS exit 0 — 91 VTT segments, **331 cues** (matches M1b baseline),
  subtitle media line present in master. DASH exit 0 — 459 m4s segments,
  text AdaptationSet + `codecs="tx3e"`, ffprobe on full manifest reads
  stream 2 = subtitle (tag tx3g). M4 marked COMPLETE; real-player
  playback validation remains a documented TODO in `work/m4/player_matrix.md`.
- Canonical smoke commands (tree ffmpeg + LD_LIBRARY_PATH tree libs + ort/lib):
  HLS: `-t 20 -filter_complex "[0:3]dvbsub2text=model=crnn_stage2en.onnx:
  vocab=vocab.txt[s]" -map 0:v -map 0:a:0 -map "[s]" -c:v libx264 -preset
  ultrafast -b:v 1500k -c:a aac -b:a 128k -c:s webvtt -f hls -hls_time 4
  -hls_list_size 0 -var_stream_map "v:0,a:0,s:0,name:prog,sname:sub,
  sgroup:subs" -master_pl_name master.m3u8 /tmp/m4_hls/%v.m3u8`
  DASH: same maps + `-metadata:s:s:0 language=eng -c:s mov_text -f dash
  -seg_duration 4 -use_timeline 0 -use_template 0 /tmp/m4_dash/manifest.mpd`

## M3 CUDA EP seam (2026-12-05) — GPU inference through the filter, parity OK
- Vendored nuget ort = **CPU-only build** (strings: "CUDA EP not enabled");
  GitHub source unreachable from this machine (network filter: every
  microsoft/onnxruntime path 404s; vscode 200 → per-repo block, not net).
  **Prebuilt GPU flavor from nuget.org works**:
  `third_party/ort/nuget-gpu/pkg/runtimes/linux-x64/native/`
  = libonnxruntime.so 36M + providers_cuda.so 276M (+tensorrt).
  Meta-pkg Microsoft.ML.OnnxRuntime.Gpu → real payload is
  **Microsoft.ML.OnnxRuntime.Gpu.Linux/1.32.0**.
- Filter seam: AVOptions `cuda=0|1`, `cuda_device=0..15`; CUDA EP appended
  via `CreateCUDAProviderOptions` → `UpdateCUDAProviderOptions(device_id)`
  → `SessionOptionsAppendExecutionProvider_CUDA_V2` (V2 pair — the V1
  `…_CUDA` takes the public struct, NOT castable to V2 opaque).
  Failure → warning + CPU EP fallback (st reset to 0).
- Runtime LD_LIBRARY_PATH for GPU runs: GPU-ort native dir +
  `/usr/local/cuda-12.8/lib64` (libcudart.so.12) +
  `.venv-parseq/lib/python3.12/site-packages/nvidia/cudnn/lib` (libcudnn.so.9).
- Smoke: 20 s slice `cuda=1` → "CUDA EP enabled (device 0)", 3 cues,
  **identical text vs CPU EP baseline** (`TEXTS IDENTICAL`).
- **Full-file benchmark (900 s UK_E4 sidecar): CUDA EP 9.7 s vs CPU EP
  48.6 s → 5.0× faster; 331 cues, FULL TEXTS IDENTICAL.**
  (CUDA run concurrent with training on GPU0 — contention included.)
- Remaining M3 ideas: TensorRT EP (`providers_tensorrt.so` present in pkg;
  needs system libnvinfer — check), CUDA-side preprocessing (swscale is
  CPU, small per-composition), FP16 model export for CUDA EP convs.
- **FP16 experiment (2026-12-05): CRNN fp16 export is NUMBLY BROKEN** —
  `export_crnn_onnx_fp16.py` (model.half(), fp16 input) exports fine and
  runs fast (7.8 s) but output is garbage
  (`W:T–bRTK80zZj4o…`, 240 junk cues vs 331) — fp16 activation overflow
  in the conv stack (no per-layer scaling; activations exceed fp16 max).
  Filter fp16 seam (AVOption `fp16=1`, FLOAT16 tensor + f32→f16 converter)
  stays **opt-in, default off**; only a numerically-safe model (e.g. PARSeq
  ViT with LayerNorm-bound activations) should use it — test winner ckpt.
- **M3 verdict: CUDA EP = 5.0× (9.7 vs 48.6 s full-file, texts identical)
  is the shipped GPU win.** TensorRT EP parked (no system libnvinfer).
  CUDA-side preprocessing not done (CPU swscale is ~ms/composition,
  inference-dominated). Scheduler threading unchanged (single filter thread).

## M2 VERDICT (2026-12-05) — PARSeq LOSES to CRNN; CRNN stays the recognizer
- Continuation run finished (400 ep, devices=1 GPU0). Best ckpt:
  `epoch=398-step=55860-val_accuracy=57.8736-val_NED=88.7588.ckpt`
  (val = 1k synthetic tail; acc 41.6→57.9 across continuation).
- Exported `work/m2/parseq_best.onnx` (91.2 MB, (B,3,32,128)→(B,49,97),
  meta ok) — NAR mode, export path proofed.
- Tile CER on held-out `_ho` gts (same tiles/scoring as CRNN baseline):
  u1 **0.5973** (CRNN 0.0634), u2 **0.4138** (0.0512),
  UK_E4 **0.7712** (0.0599), BBCParliament **0.6483** (0.0376)
  → PARSeq avg **0.6077** vs CRNN avg **0.0530**.
- Diagnosis: model learns synthetic val (57.9% exact) but real-tile
  predictions are garbage (`andirfirfulytoftayartwall`) — fresh eng96
  head + 17.8k-tile fine-tune overfits synthetic glyphs, catastrophic
  forgetting of the pretrained 28M-image world; 400 ep not enough.
- **Verdict: keep CRNN (crnn_stage2en, tile avg 0.0530 / filter CER
  0.0559). PARSeq path stays available (filter seam + export proven) for
  a larger real-tile recipe if ever revisited.**
- GPU lock released (`/dd2/andrei/dvbsub2/.gpulock` deleted).

## M5 TTML/`stld` path VERIFIED (2026-12-05) — PRD 6.2 bullet 3 CLOSED
- `ttmlenc.c` patch: `#include "ass.h"` + in `ttml_encode_init`, call
  `ff_ass_subtitle_header_default(avctx)` when `!avctx->subtitle_header`
  (filter-fed streams have no source decoder to copy the header from —
  ffmpeg_enc.c:307 only copies it from a decoder; that was the
  AVERROR_INVALIDDATA "Error while opening encoder"). webvttenc already
  tolerates NULL, which is why HLS worked unpatched.
- No filter change needed: `emit_cue` already sends `SUBTITLE_ASS`
  payloads in the 9-field dialogue format that `ff_ass_split_dialog`
  (used by ttmlenc frame encode) accepts.
- Verified with `-c:s ttml` on the canonical UK_E4 pipeline:
  sidecar `.ttml` = valid IMSC doc; **full-file 331 cues = baseline
  parity**; MP4 → `ffprobe stream,2,subtitle,stpp`; DASH → manifest +
  ffprobe reads subtitle stream + 7 packets over 8 fragments (120 s).
  The manifest codec string was `stld` at this point — superseded by
  `stpp` after player validation (see M6): `stld` is the DVB-profile
  spelling, the DASH-IF text-profile string is `stpp`; the in-fragment
  track handler is `stpp`.
- Gotcha (pre-existing, not TTML): ffprobe with a **relative** manifest
  path in a subdirectory double-joins the base URL
  (`dash/dash/init-stream0.m4s`) and fails; run ffprobe from inside the
  segment dir or use an absolute path.
- Canonical TTML media now lives in `work/m6_players/` (HLS +
  dash_tx3e + dash_stld dirs, now `codecs="stpp"`); `/tmp` gets
  cleaned between commands, so keep test media under `work/`. Same
  filter maps as M4 section; `mkdir -p` the DASH output dir first
  (dashenc does not create it → ENOENT on header write).

## M6 Real-player playback validation COMPLETE (2026-12-05) — web players
Harness `work/m6_players/`: Playwright 1.65 + system Chrome headless
(node 24.20; npm hls.js 1.7.4, shaka-player 5.3.7, dashjs 5.3.0),
media served by `python3 -m http.server 8123` (start with
`(python3 -m http.server 8123 ... &)`); `node run.mjs` → `results.json`;
pages in `pages/` + cue recorder `common.js`. Success = rendered cue
texts match ground truth ("OK, Jimmy Figgis." / "Where the hell are
you?" / "Oh, Larry."). 60 s slices, canonical maps, `-seg_duration 4`.

Final matrix: hls.js+HLS **3/3**, Shaka+HLS **3/3**, Shaka+DASH-TTML
**3/3**, dash.js+DASH-TTML **3/3** (`CAPTION_RENDERED` ×3);
Shaka+tx3e **0/3** and dash.js+tx3e **0/3** (video plays, cues silently
dropped). PRD 6.2 empirically confirmed: ship HLS WebVTT + TTML `stpp`
DASH for players; `tx3e` is ffmpeg-pipeline-only. Safari/ExoPlayer/VLC
are NOT testable on this Linux box (documented in player_matrix.md).

Two real ffmpeg bugs found and fixed, commit `605c425d8a`:
1. dashenc emitted `codecs="stld"` (1cb3954fd3) → Shaka's text codec
   whitelist (`vtt/wvtt/stpp`) drops the AdaptationSet silently.
   `stld` is the DVB spelling; DASH-IF string is `stpp` → both dashenc
   sites now emit `stpp`.
2. `movenc_ttml.c` zero-length fragment window: when the video track's
   `end_pts` lags the subtitle packet that triggers the flush, the
   calculated window collapses to `end == start` → cues clipped to
   `begin == end`, delayed a fragment; only the first cue rendered.
   Fixed by requiring `calculated_end > calculated_start` before using
   the time-limited path (falls back to the dynamic window). Verified:
   per-chunk windows now carry full cue spans (e.g.
   `('00:00:04.735','00:00:07.735')`), Shaka+dash.js render 3/3.

Player API gotchas (in `pages/`): Shaka 5 removed `getTracks`/
`selectTrack` → `getTextTracks()` + `selectTextTrack(t)` after
`load()` resolves, plus native `textTrack.mode="showing"`; HLS master
has no LANGUAGE → don't filter tracks by lang; release Shaka has no
`shaka.log` (guard `if (shaka.log)`). dashjs 5: `initialize(v, url,
true)` required (attachView/attachSource before init throw "MediaPlayer
not initialized"); `enableText(true)`, `attachTTMLRenderingDiv(div)`,
event name `TEXT_TRACKS_ADDED`.

## M7 PaddleOCR PP-OCRv4 benchmark — VERDICT 2026-12-07: PP-OCRv4 WINS (champion = zero-shot, avg CER 0.0157)
User directive 2026-12-05: "work only on files, don't need real time, can have
bigger gpu resources (eg 2 rtx 3090) to hold big model. PaddleOCR (PP-OCRv4)".
Benchmark of PP-OCRv4 rec vs CRNN (avg tile CER 0.0530) on the same tiles +
scoring harness as M2. Offline/file mode, no ffmpeg-filter integration (yet).

Environment (all working, verified pre-reboot):
- Repo: `third_party/PaddleOCR` @ tag **v2.8.1** (classic tools/train.py).
- Venv: `.venv-paddle` (py3.12) — **paddlepaddle-gpu 2.6.1 cu118**
  (from `-f https://www.paddlepaddle.org.cn/packages/stable/cu118/`),
  numpy 1.26.4, imgaug 0.4.0, opencv-headless 4.10, shapely, lmdb.
- **GPU gotcha**: paddle 2.6.1 needs **cuDNN 8** (NOT the cudnn-9 used by
  CUDA-ORT runs): `pip install nvidia-cudnn-cu11==8.9.6.50`, then create
  `ln -s libcudnn.so.8 libcudnn.so` in `site-packages/nvidia/cudnn/lib/`
  (paddle dynload probes the plain soname) and
  `export LD_LIBRARY_PATH=/dd2/andrei/dvbsub2/.venv-paddle/lib/python3.12/site-packages/nvidia/cudnn/lib:$LD_LIBRARY_PATH`.
  Verified: `paddle.ones([2,2]).sum() on gpu:0` = 12.0, cuDNN 8.9 loaded.
  GPUs: nvidia-smi indices 0,2 = 3090s, index 1 = 3080 Ti (sibling, don't
  touch) — **but CUDA ordinals (what paddle/launch use) are FASTEST_FIRST:
  0=3090, 1=3090, 2=3080 Ti** (verified via get_device_properties). So
  train.sh uses `paddle.distributed.launch --gpus "0,1"` and NO
  FLAGS_selected_gpus.
- Models (`models/`): `en_PP-OCRv4_rec_infer` (10 MB, zero-shot),
  `en_PP-OCRv4_rec_train/best_accuracy` (65.7 MB params, fine-tune init),
  `ch_det_server_infer` (bonus full-pipeline). Official CDN
  `paddleocr.bj.bcebos.com/PP-OCRv4/{english,chinese}/...tar` (the
  `.../en_server_ppocrv4_*` names 404 — canonical names are
  `en_PP-OCRv4_rec_{infer,train}.tar`).
- Data (`work/m7/data/`): LMDB dump via `dump_lmdb.py` → train 17,856
  (= CRNN/PARSeq recipe: 14,856 synthetic eng2 + 3,000 real) + val 1,000
  synthetic tail; `rec_gt.txt` lists + PNGs.
- Dict: `work/m7/dict_97.txt` = en_dict.txt (95) + `£` `–` (the only
  vocab.txt chars missing from en_dict; vocab line = 73 chars incl. space).
- Config `work/m7/pocv4_tile.yml`: SVTR_LCNet (PPLCNetV3-0.95 + SVTR CTC
  head + NRTR head), 48×320, Adam cosine 5e-4 warmup 5, 100 ep, bs 64/GPU,
  SimpleDataSet; pretrained init loads trunk only (en head 97 cls vs 99 →
  ppocr skips shape-mismatched params).
- Scoring: `work/m7/eval_paddle.py` mirrors `work/m2/eval_crnn.py` exactly
  (tight-bbox tiles, engine final selection k=max(4,len-3), pts-match
  offset 0, CER + line-acc).

ZERO-SHOT RESULT (2026-12-06, en_dict, 4 `_ho` sets, same harness):
  UK_E4 0.0076 | u1 0.0209 | u2 0.0065 | BBCParliament 0.0276 → avg **0.0157**
  (vs CRNN champion 0.0530, PARSeq 0.6077 — zero-shot PP-OCRv4 already beats
  the champion 3.4×). BBCParliament CER carries the £– penalty (en_dict lacks
  them; fine-tune uses dict_97.txt).
- eval_paddle.py fixes applied: `Config(pdmodel, pdiparams)` (dir has no
  `__model__`), output `copy_to_cpu()`, decode returns `(text, prob)` tuples.
- venv extras installed: requests, tqdm, rapidfuzz (train.py chain needs all).
- train.sh REWRITTEN to gpulock skill protocol (lock.sh acquire → nonce →
  trap release incl. failure; 4h stamp refresh loop; launch `--gpus "0,1"` =
  the two 3090s via CUDA ordinals, NO FLAGS_selected_gpus;
  FLAGS_allocator_strategy=auto_growth — paddle 2.6 prealloc OOMs when a
  sibling transiently occupies a 3090).
- Fine-tune #1 DONE 2026-12-06 (100 ep, lr 5e-4 cosine, out/best_accuracy
  @ ep90, val acc 0.472). Scored with dict_97 on the 4 `_ho` sets:
  UK_E4 0.0240 | u1 0.0590 | u2 0.0072 | BBCParliament 0.0182 → avg **0.0271**
  — OVERFIT: degraded vs zero-shot on UK_E4/u1 (synthetic-heavy corpus
  dominates; pseudo-label noise ~5% CER contributed; val-acc-based
  best-epoch pick on synthetic val is not predictive of real `_ho`).
  Still 2× better than CRNN champion 0.0530. Zero-shot PP-OCRv4 (0.0157)
  remains the leader.
- Re-tune DONE 2026-12-07 (lr 1e-4, 40 ep, out2/best_accuracy):
  UK_E4 0.0327 | u1 0.0247 | u2 0.0072 | BBCParliament 0.0295 → avg **0.0160**
  — recovers to zero-shot parity (FT1's 0.0271 overfit fixed).
- **M7 VERDICT: PP-OCRv4 wins decisively.** Champion = zero-shot
  en_PP-OCRv4_rec_infer, avg CER **0.0157** (3.4× CRNN champion 0.0530,
  39× PARSeq 0.6077). Fine-tunes (0.0271 / 0.0160) don't beat zero-shot:
  pseudo-label noise (teacher CER ~5% on fresh tiles) is the limiting
  factor; synthetic-heavy corpus + 5e-4 lr overfits (UK_E4/u1 degrade).
  Models: out2/infer (re-tuned), models/en_PP-OCRv4_rec_infer (champion).

SHARED-TREE NOTE (evidence 2026-12-06): the ffmpeg tree working dir now
carries **sibling-project uncommitted changes** (`libavfilter/Makefile`,
`allfilters.c`, `vf_dvbsub2text.c` width-bucket export wiring, new
`libavfilter/vf_qp_probe.c` — that is dvbsub's work, see mycelium #727).
Our dvbsub2 commits are safe in history (`dvbsub2text` @ 22550a9e80 →
6946f3b0f9, not pushed). From dvbsub2 sessions: do NOT stage/commit the
sibling's changes; expect their filter in shared-tree builds.

## M8 tsduck corpus pseudo-labeling (2026-12-06) — merged into M7 corpus
User request 2026-12-06: "i've downloaded some ts in /dd2/andrei/claude/tsduck
. can you use them for better training ?" (90 files, 23 GB, verified corpus).
- Scan (`work/m8/scan_subs.py` → scan_subs.tsv): 57 subtitle-bearing, 22
  bitmap-bearing; **teletext** streams (Australia/France/Poland/Russia/
  Netherlands) are NOT extractable by extract_dvbsub. English bitmap set =
  uk-freeview ×5 + sky_282E_10714 (all eng streams verified; 482000000 =
  sibling duplicate, skipped).
- Extraction (`/dd2/andrei/dvbsub/tools/extract_dvbsub`): 2,935 tiles in
  `work/m8/real/<name>/pid*/` (tool gotcha: its mkdir is non-recursive →
  pre-create `real/<name>` dirs; needs tree LD_LIBRARY_PATH).
- Pseudo-label (`work/m8/pseudo_label.py` + champion
  `/dd2/andrei/dvbsub/runs/crnn_stage6en.pt`): per-rect greedy CTC +
  conf = mean softmax over emitted steps → `work/m8/pseudo/<name>.tsv`.
  conf median 0.963; conf is NOT a reliable quality signal (garbled lines
  score 0.92+; champion CER on fresh tiles ≈5%).
- Merge (`work/m8/merge_pseudo.py --conf 0.95 --dup 8`): gate 0.95 → 1,931
  rows; dedup by (png-md5, text) → **1,004 unique tiles ×8 = 8,032 lines**
  → `work/m7/data/train/rec_gt_tsduck.txt` + `img_tsduck/*.png` (parallel
  subtitle streams duplicate events heavily — 927 dupes).
- pocv4_tile.yml: train label_file_list now lists rec_gt.txt +
  rec_gt_tsduck.txt (25,888 rows, 202 iters/epoch).
- Note: "list index out of range" print in workerlog is benign (ppocr
  set_epoch_as_seed bare-except for rec mode, no MakeBorderMap).

## M9 dual-engine filter wiring (2026-12-07) — CRNN + PP-OCRv4 both live
User directive 2026-12-07: "keep both PP-OCRv4 and CRNN — wire both".
Engine is auto-selected from `<model>.onnx.meta.json` `"arch"` (no new
filter options): arch "ppocrv4" → `ppocr_ocr()`, arch "crnn" → CRNN path
(+width buckets), "parseq" → parseq.
- **Export (task #16 DONE): `work/m7/onnx/ppocrv4_rec.onnx`** (7.3 MB) via
  paddle2onnx **1.1.0** Python API (`c_paddle_to_onnx`; the 2.1 CLI wants
  paddle ≥3.0, the 1.1.0 CLI has an arg-mismatch bug — call the py wrapper
  directly). ZERO custom ops (pure standard ONNX); dynamic batch+width;
  input "x" [N,3,48,W], output "softmax_2.tmp_0" [N,T,97] (T=W/8).
  Python-ORT parity: CER identical to paddle zero-shot (0.0076/0.0209/
  0.0065/0.0276) — export is lossless. `work/m7/eval_onnx.py` = harness.
- **Filter (worktree `third_party/ffwt`, branch `dvbsub2text_dual` @
  6946f3b0f9** — clean worktree, sibling's shared-tree changes untouched):
  `is_ppocrv4` meta flag, `ppocr_ocr()` (3ch luma replicate, cv2-parity
  resize, (v/255-.5)/.5, dynamic W 16..320 NO padding, fp16 opt-in),
  session-read output name (`out_name`), ppocrv4 skips width buckets.
- **Two gotchas found via tensor/logits dumps (filter→/tmp/ppdump*):
  (1) crop_rect_luma must NOT force luma[0]=0** — background keeps its
  palette luma (UK_E4 bg = 0x008800 ≈ 80); forcing black garbles PP-OCRv4
  (CRNN was robust to it). data.py/harness parity = no forcing.
  **(2) ppocr CTC table is [blank, chars1..96] — blank at index 0**, not
  last: decode maps argmax a → c=(a+nc-1)%nc (blank→n_vocab, chars→0..95).
  vocab file `work/m7/vocab_ppocrv4_en.txt` = en_dict 95 chars + space.
- Parity (task #19) **DONE 2026-12-07**: `work/m7/run_filter_dual.sh`
  scores BOTH engines through the filter on the 4 TS — results in
  work/m7/onnx/*_{ppocrv4,crnn}.vtt. Scoring fixed via new
  `work/m7/score_vtt.py` (robust: searches candidate offsets instead of
  assuming cue[0]==gt[0] — the old m1 scorer mispaired when a leading cue
  was absent from the 30-line gt sample; mirrors eval_onnx.py: pts-group
  regions, engine-finals dedup, whitespace-normalized join). Fair numbers:
  **filter ppocrv4 avg CER 0.0146** (UK_E4 0.0054, u1 0.0209, u2 0.0050,
  BBCParliament 0.0270) — matches/beats the Python champion 0.0157;
  **filter crnn avg CER 0.0238** (UK_E4 0.0338, u1 0.0361, u2 0.0159,
  BBC 0.0094). The old CRNN baseline 0.0530 was inflated by the scorer's
  offset/join bugs, not by the engine.
- ffmpeg binary smoke (30 s UK_E4, CUDA EP): cues byte-match the Python
  champion ("OK, Jimmy Figgis." / "Where the hell are you?" / "Oh, Larry.").

## test.sh burn-in harness (2026-12-07) — committed 5052bb9, timing fix 5e9cf80
`./test.sh <input.ts> <output.mp4>` runs BOTH engines on a FILE and
burns subtitles into MP4 (`subtitles=` libass): `<output>_ppocrv4.mp4`
(CUDA EP, ordinal 0) + `<output>_crnn.mp4` (CPU EP), sidecar `.vtt`
kept next to each.
- **Timing bug (user: "subs show up a tad in advance")**: sidecar cues
  are stamped from the SUBTITLE stream start; the burned video timeline
  starts at the VIDEO stream start. UK_E4.ts delta = 43340.017500 −
  43337.477656 = **2.539844 s** → cues rendered ~2.54 s early. MKV
  track-delay route failed (webvtt-in-mkv start_time N/A,
  -output_ts_offset not honored) → final fix: probe both stream
  start_times, shift every VTT cue timestamp (both sides of `-->`) by
  the delta, clamp ≥0. Verified on full UK_E4.ts: `00:00:02.540`
  "OK, Jimmy Figgis.", `00:00:04.500` "Where the hell are you?",
  `00:00:09.620` "Oh, Larry." — 331 cues, video-relative.
- Eyeball outputs: `/tmp/uke4e_ppocrv4.mp4`, `/tmp/uke4e_crnn.mp4`
  (118 MB each) + `/tmp/uke4e_*.vtt`.

## Release package (2026-12-07) — dist/dvbsub2text-20261207/
Self-contained upload for external testers (zips, not in git):
`dist/dvbsub2text-{cpu,gpu}-20261207.zip` — `bin/ffmpeg+ffprobe` (tree
build, branch dvbsub2text) + **bundled** `libav*.so` in `lib/` (binary
must NOT fall back to /usr/local/lib — sibling tree) + bundled CPU-EP
`libonnxruntime.so` + models (ppocrv4 7.3M, crnn 17.3M, vocab/charset)
+ portable `test.sh` (paths relative to script dir; Δ-shift kept;
PP-OCRv4 auto-GPU when `lib/gpu/`+nvidia-smi, CRNN CPU) + README.
GPU zip adds `lib/gpu/`: providers_cuda 276M + cuDNN 9 + cuBLAS/cuBLASLt
13 + cuRT + curand (1.9G raw; driver `libcuda.so.1` not bundled).
CPU zip 52.6M. Smoke + full test.sh run on UK_E4.ts: 331 cues, MP4s
118.2M, timing shifted — `/tmp/pkgtest/out_*.mp4`.

## Next steps (all M0–M6 milestones COMPLETE 2026-12-05)
1. ~~Real-player playback validation per `work/m4/player_matrix.md`~~
   **DONE for web players — see M6 section.** Remaining rows (Safari,
   ExoPlayer, VLC) need a Mac/Android/TV environment, not this box.
2. ~~TTML/`stld` path in dashenc (PRD 6.2 bullet 3)~~ **DONE — M5
   section above; all three TTML targets mux-validated.**
3. ~~Commit the 9.1-tree patches~~ **DONE 2026-12-05: branch
   `dvbsub2text` @ 22550a9e80** (base 946fcce07b; 16 files;
   m0_mp4*.mp4 test artifacts left untracked).
4. Only if revisited: PARSeq needs a bigger REAL-tile recipe (current
   17.8k synthetic-heavy mix overfits; verdict history in M2 section).

**Next unfinished task:** none open for M9 — PP-OCRv4 champion is now wired
into `vf_dvbsub2text.c` (dual-engine, see M9). M6 dual-engine player matrix
**COMPLETE 2026-12-07** (`work/m7/run_m6_dual.sh`, `results_{ppocrv4,crnn}.json`):
hls.js+HLS 3/3, Shaka+HLS 3/3, Shaka+DASH-TTML 3/3, dash.js+DASH-TTML 3/3,
tx3e rows 0 (documented pipeline-only) — identical for BOTH engines.
Shaka+TTML was 2/3: root cause — the dvbsub2text output stream ignores `-t`
(subtitles outrun video/audio EOF), so a plain `-t 12` DASH slice emitted
~141 text segments (canonical used `-shortest` → 2); Shaka stalls on the
flood, dash.js tolerates it. Fix: `-t 13 -shortest` on the DASH commands
(-shortest stops at the video end; -t 13 so the final cue window
9.855-12.855 closes before the stop -> EOF flush writes the last chunk).
TTML content verified byte-identical to canonical throughout.

**Repo state 2026-12-07:** dvbsub2 initial commit `a124186` created (local
only — repo has no remote, nothing to push). ffmpeg `dvbsub2text` branch
@ 6946f3b0f9 stays local (origin is upstream FFmpeg, not pushable).

## Changed files
- (this file) dvbsub2/HANDOFF.md
- **ffmpeg-src: COMMITTED 2026-12-05 — branch `dvbsub2text`,
  commit 22550a9e80 (base 946fcce07b): 16 files (vf_dvbsub2text.c +
  vendored ort headers, buffersrc/buffersink/avfiltergraph/formats,
  Makefile/allfilters, fftools routing ×3, configure, dashenc.c).
  Test artifacts m0_mp4*.mp4 left untracked.**
- **ffmpeg-src: COMMITTED 2026-12-05 — `1cb3954fd3` on `dvbsub2text`:
  ttmlenc.c (default-header synth for filter-fed encodes), dashenc.c
  (stld codec fallback, both sites), vf_dvbsub2text.c (cuda/cuda_device/
  fp16 options). Not pushed.**
- **ffmpeg-src: COMMITTED 2026-12-05 — `605c425d8a` on `dvbsub2text`:
  dashenc.c stld→stpp (both sites, DASH-IF string); movenc_ttml.c
  zero-length TTML fragment window fix. Player-validated (M6).
  Not pushed.**
- **ffmpeg-src: COMMITTED 2026-12-05 — `6946f3b0f9` on `dvbsub2text`:
  vf_dvbsub2text.c snprintf buffers 4096→4200 (path+suffix truncation)
  + FF_ARRAY_COUNT→FF_ARRAY_ELEMS. Not pushed.**
- work/m0/: m0_mp4.mp4, m0_check2.vtt, m0_check.srt, hls/
- work/m6_players/: HLS + DASH test media, pages/ (6 player pages +
  common.js cue recorder), run.mjs (Playwright runner), results.json
- work/m4/player_matrix.md: playback-verified rows (2026-12-05)

## Compile/build notes
- Always build with `-j 32` / `-j $(nproc --all)` per global CLAUDE.md
  (bare `nproc` misreports 1; `nproc --all` = 32, verified 2026-11-06).
- ffmpeg binary links installed /usr/local/lib libs → run tree build with
  `LD_LIBRARY_PATH=<tree>/libavfilter:...codec:...format:...util:...swscale:...swresample:...avdevice`.
