# Product Requirements Document
## DVB-SUB to Text Subtitle Transcoder for FFmpeg
### Real-time GPU OCR, WebVTT/HLS, MPEG-DASH, and MP4 subtitle tracks

**Document version:** 1.0  
**Date:** 2026-12-05  
**Status:** Engineering specification / implementation-ready baseline  
**Target platform:** Ubuntu 24.04, Python 3.12 for training and tooling, C/C++ FFmpeg integration, NVIDIA CUDA GPUs

---

## 1. Executive summary

Build an FFmpeg-integrated system that decodes DVB bitmap subtitles carried in MPEG-TS, recognizes their text with a DVB-specialized deep-learning OCR model, and emits selectable text subtitle streams.

The system must support:

1. **Live HLS:** convert one or more DVB subtitle PIDs into WebVTT subtitle renditions and package them with live HLS video/audio.
2. **Live MPEG-DASH:** convert DVB subtitles into text subtitle AdaptationSets, preferably WebVTT in supported profiles and/or IMSC/TTML where required by the target player ecosystem.
3. **Offline MP4:** convert DVB subtitle tracks in MPEG-TS files into selectable MP4-compatible text subtitle tracks, normally `mov_text`/3GPP Timed Text (`tx3g`). Where fragmented MP4 and the target player support it, evaluate WebVTT-in-ISOBMFF (`wvtt`) as an additional output.
4. **SRT/WebVTT sidecars:** optionally write `.srt` and `.vtt` files for each selected language/PID.
5. **Multiple PIDs:** process several DVB subtitle services concurrently while preserving PID, language, DVB composition timing, and stream metadata.

The OCR system uses a trainable recognition model, with a Vision Transformer recognizer (PARSeq or an evaluated equivalent), GPU preprocessing, optional text-region segmentation, ONNX export, and TensorRT FP16 inference. The implementation must be able to fall back to CPU OCR or report low-confidence events without silently inventing text.

### Critical FFmpeg architecture constraint

A conventional FFmpeg `AVFilter` filter graph does not provide a general mechanism for taking decoded `AVSubtitle` bitmap objects and creating new subtitle streams that a muxer can select as output streams. A filter that only emits video frames or burns text into video does **not** satisfy this product.

The project must therefore implement a small FFmpeg integration layer that can be exposed through an FFmpeg filter-like workflow but also has explicit subtitle-stream creation and muxing support. Preferred design:

- a DVB subtitle decoder adapter that receives decoded subtitle rectangles/compositions and timing;
- a reusable OCR/transcription library;
- a subtitle event/packet generator;
- an FFmpeg CLI integration (custom FFmpeg patch, dedicated transcoding component, or carefully designed libavformat orchestration) that creates real `AVStream` subtitle outputs and passes them to HLS, DASH, and MP4 muxers.

A prototype may include a video-filter adapter for debugging/visualization, but a burn-in filter alone is not an acceptable final implementation. The design review must document the exact FFmpeg version/API integration and demonstrate actual selectable subtitle tracks in output containers.

---

## 2. Problem statement

DVB subtitles are bitmap compositions. Standard FFmpeg workflows can copy or render these subtitle streams, but they do not directly convert their glyphs into editable/searchable text subtitle formats. Broadcasters and media operators need a way to:

- retain video and audio while replacing bitmap DVB subtitle tracks with text tracks;
- produce text subtitle renditions for adaptive streaming;
- reduce bandwidth and improve subtitle interoperability;
- preserve subtitle language and timing;
- convert archived MPEG-TS recordings into MP4 files with selectable text subtitles;
- process multiple subtitle PIDs/services in real time.

Generic OCR is often inefficient or inaccurate on broadcast subtitle artwork. DVB-specific rendering characteristics (palette, transparency, outlines, bitmap artifacts, fixed broadcast layouts, and repeated compositions) should be exploited.

---

## 3. Goals

### 3.1 Functional goals

- Decode DVB subtitles from MPEG-TS using FFmpeg's DVB subtitle decoder.
- Identify and process multiple subtitle PIDs in one transport stream.
- Extract the actual decoded bitmap subtitle composition, palette/alpha where available, display region, and presentation timing.
- Detect text lines/regions and recognize text using a trainable OCR model.
- Preserve start/end times using original MPEG-TS timestamps and DVB display/clear events.
- Emit valid WebVTT, SRT, TTML/IMSC (optional target), and MP4 `mov_text` subtitle packets.
- Package live WebVTT renditions in HLS.
- Package text subtitle AdaptationSets in DASH.
- Mux selectable subtitle tracks into MP4 files.
- Keep video/audio bitstreams unchanged when the user requests stream copy.
- Support per-PID language mapping, selection, naming, and output configuration.
- Operate continuously with bounded latency and memory.

### 3.2 Performance goals

Initial targets to validate on an RTX 4080-class GPU:

- 10 simultaneous DVB subtitle PIDs/services in a representative broadcast workload.
- At least 50 new/changed subtitle compositions per second aggregate under the benchmark profile.
- OCR processing latency: p95 under 100 ms per previously unseen composition.
- End-to-end live subtitle publication latency: p95 under 500 ms, excluding configured muxer segment publication delay.
- No lost subtitle display/clear events in the test corpus.
- 24-hour soak test without unbounded memory growth, deadlock, or timestamp drift.
- GPU utilization and queue depth observable per PID.
- Graceful operation if CUDA/TensorRT is unavailable, with configurable CPU fallback or explicit failure.

These are engineering acceptance targets, not guaranteed performance claims. The benchmark profile, model, input resolution, number of PIDs, and GPU must be recorded with every result.

### 3.3 Quality goals

- High character accuracy on held-out real DVB subtitle broadcasts.
- Confidence scores at word/line/cue level.
- Preserve line breaks and basic formatting where possible.
- Avoid duplicate cues and spurious text during bitmap transitions.
- Never silently replace uncertain recognition with fabricated text.
- Provide optional low-confidence logging, review output, and bitmap fallback.

---

## 4. Non-goals

- Speech recognition or audio transcription.
- Translation, paraphrasing, summarization, or subtitle rewriting.
- Recovering text that is absent or unreadable in the DVB bitmap.
- Burning subtitles into video as the primary output.
- Replacing DVB decoding with OCR over the full video picture.
- Guaranteeing perfect recognition of every font, language, or damaged broadcast.
- Reconstructing rich subtitle animation beyond what the selected text format and player can represent.
- DRM decryption or conditional-access handling.

---

## 5. Users and primary workflows

### 5.1 Live broadcast operator

Input: live MPEG-TS with video, audio, and several DVB subtitle PIDs.  
Output: HLS or DASH with video/audio and one text subtitle rendition per configured language/service.

### 5.2 VOD/archive operator

Input: recorded `.ts`/`.m2ts` file.  
Output: MP4 with copied or transcoded video/audio and selectable `mov_text` subtitle tracks; optionally external VTT/SRT files.

### 5.3 Integrator/developer

Input: decoded DVB subtitle events or an FFmpeg process.  
Output: reusable C/C++ API, FFmpeg CLI integration, metrics, model configuration, and test harness.

---

## 6. Scope and output format requirements

| Workflow | Required output | Notes |
|---|---|---|
| Live HLS | WebVTT subtitle renditions | Use HLS subtitle media playlists and `EXT-X-MEDIA`/`SUBTITLES` associations |
| Live DASH | WebVTT and/or TTML/IMSC text AdaptationSets | Validate exact profile/player compatibility |
| Offline MP4 | `mov_text` (`tx3g`) subtitle tracks | Broad MP4 ecosystem compatibility; verify target players |
| Fragmented MP4 | Evaluate `wvtt` | Only enable where muxer/player interoperability is proven |
| Sidecar | WebVTT and SRT | One file per selected service/language |
| Debug | JSON event log and optional bitmap snapshots | For QA and timing/OCR diagnostics |

### 6.1 HLS requirements

- Generate one subtitle rendition per selected DVB subtitle service/language.
- Write valid WebVTT segments and subtitle media playlists.
- Add correct subtitle rendition declarations to the master playlist.
- Associate subtitle renditions with the intended video variants.
- Preserve cue timing against the media presentation timeline.
- Support live playlist sliding windows, segment retention/deletion, discontinuities, program date-time where configured, and encoder restarts.
- Support configurable subtitle segment duration and cue-crossing segment behavior.
- Ensure subtitle playlists and media segments are published atomically or safely enough to avoid clients fetching incomplete files.
- Do not assume that HLS subtitle segment boundaries equal DVB subtitle event boundaries.

### 6.2 MPEG-DASH requirements

- Generate a separate text subtitle AdaptationSet for each configured language/service.
- Support WebVTT in a DASH profile/player combination that accepts it.
- Evaluate TTML/IMSC as an alternative for broad broadcast/OTT compatibility.
- Generate correct Period/timeline timing and segment references.
- Handle MPD updates, live window eviction, discontinuities, and encoder restarts.
- Document player compatibility matrix; do not claim universal WebVTT-in-DASH support.

### 6.3 MP4 requirements

- Create one selectable subtitle track per chosen DVB subtitle PID/service.
- Default output codec: `mov_text` / `tx3g`.
- Preserve language tags, track titles/handler names, disposition/default selection, and stream metadata where possible.
- Use source PTS/time base to maintain synchronization.
- Support video/audio stream copy where compatible.
- Support configurable video/audio transcoding independently of subtitle OCR.
- Optionally write external VTT/SRT.
- Validate output using `ffprobe`, packet inspection, and playback in a defined player matrix.
- Document limitations in styling, positioning, italics, and multi-region layout when mapping DVB graphics to text formats.

---

## 7. System architecture

### 7.1 High-level pipeline

```text
MPEG-TS input (file, UDP, SRT, RTP, etc.)
             |
             v
       libavformat demux
             |
       PID / stream selection
             |
             v
   FFmpeg DVB subtitle decoder
             |
    decoded subtitle events
  (bitmap rects, palette, PTS,
   display/clear, composition)
             |
             v
       DVB event adapter
             |
    normalize / compose / hash
             |
       change detection
             |
       OCR work scheduler
             |
     GPU preprocessing (CUDA)
             |
   optional text-region detector
             |
    ViT text recognizer (PARSeq
      or benchmark-selected model)
             |
     confidence + postprocess
             |
       event reconstruction
             |
   per-PID subtitle timeline engine
             |
      subtitle packet writer
             |
     +-------+--------+---------+
     |                |         |
   WebVTT           TTML     mov_text
     |                |         |
    HLS              DASH      MP4
```

### 7.2 Main modules

1. **Input/demux adapter**
   - Open any input supported by libavformat.
   - Enumerate subtitle streams and identify DVB subtitle codec streams.
   - Preserve stream index, PID/program association, language metadata, codec extradata, and time base.
   - Handle discontinuities and timestamp wrap/reset.

2. **DVB subtitle decoder adapter**
   - Use FFmpeg's DVB subtitle decoding path.
   - Extract decoded subtitle rectangles/compositions, palette, alpha, geometry, and event timing.
   - Handle display and clear events, page/region/object composition, and multiple rectangles.
   - Do not OCR compressed DVB subtitle PES packets directly.

3. **Composition normalizer**
   - Convert decoder output into a canonical image/region representation.
   - Preserve transparent pixels and palette semantics.
   - Normalize dimensions and color space for model input.
   - Optionally retain original bitmap and metadata for diagnostics/fallback.
   - Handle multiple text regions and non-text graphics.

4. **Change detector and cache**
   - Hash normalized regions/compositions.
   - Reuse OCR results for identical compositions.
   - Cache key must include relevant image content and preprocessing/model version.
   - Avoid cache collisions; use a strong content hash.
   - Cache eviction must be bounded and observable.
   - Distinguish repeated text with different timing from a new OCR job.

5. **OCR scheduler**
   - Queue only new/changed regions.
   - Batch across PIDs where latency allows.
   - Apply per-PID fairness and queue limits.
   - Prioritize live deadline over throughput.
   - Expose backpressure and overload policy.
   - Support per-GPU worker configuration and optional multi-GPU inference.

6. **GPU preprocessing**
   - Crop regions, remove irrelevant transparent margins, normalize palette/alpha, resize while preserving glyph proportions.
   - Avoid unnecessary CPU↔GPU copies.
   - Batch crops efficiently.
   - Provide CPU reference implementation for correctness tests.

7. **Text detection / segmentation**
   - Start with deterministic connected-component/geometry heuristics or a lightweight CNN.
   - Add learned detector only if real DVB corpus shows that heuristics are insufficient.
   - Separate text from logos, icons, speaker labels, and decorative elements.
   - Support multiple lines and multiple regions.

8. **Text recognition**
   - Benchmark PARSeq, SVTRv2, ViTSTR, and a compact CNN/CTC baseline.
   - Select by accuracy, latency, memory, licensing, language coverage, and TensorRT compatibility.
   - Recognize complete lines or word crops depending on benchmark results.
   - Return Unicode text, token/character confidence, and model metadata.
   - Support language-specific or multilingual vocabularies.
   - Do not use a large general-purpose vision-language model for the real-time hot path unless benchmarks prove it necessary.

9. **Post-processing**
   - Unicode normalization (NFC).
   - Configurable punctuation/spacing normalization.
   - Language-aware dictionaries only as a conservative correction layer.
   - Preserve capitalization, accents, punctuation, and line breaks.
   - Never silently “correct” low-confidence words without retaining raw model output and confidence.

10. **Subtitle timeline engine**
    - Convert source PTS/time base to a stable presentation timeline.
    - Pair recognized display events with clear/replacement events.
    - Handle a new composition replacing an existing one.
    - Merge identical consecutive text when appropriate.
    - Avoid overlapping duplicate cues.
    - Keep per-PID timelines isolated.
    - Define behavior for missing clear events, discontinuities, stream end, and truncated input.
    - Preserve source timing; do not use OCR completion time as subtitle start time.

11. **Subtitle encoders / packet writer**
    - Convert normalized cue events into WebVTT, SRT, TTML/IMSC, and `mov_text` packets.
    - Escape format-specific markup correctly.
    - Map supported styling conservatively.
    - Provide explicit behavior for unsupported position/region styling.
    - Maintain monotonic timestamps and valid cue durations.

12. **Muxing/packaging integration**
    - Create actual output subtitle streams.
    - Integrate with HLS, DASH, and MP4 muxers.
    - Ensure subtitle stream metadata and language tags survive muxing.
    - Support independent output of sidecar files.
    - Keep video/audio stream copy or transcoding independent of OCR.

13. **Observability**
    - Structured logs, counters, histograms, per-PID metrics, GPU metrics, queue metrics, and event trace IDs.
    - Optional debug overlay and bitmap/cue dump.
    - No subtitle text in logs by default if privacy-sensitive; provide opt-in diagnostic logging.

---

## 8. FFmpeg integration design

### 8.1 Required product behavior

The user-facing workflow should feel native to FFmpeg and be controllable from an FFmpeg-style command line. The final implementation must create real subtitle output streams or sidecar outputs, not merely render text into video.

### 8.2 Recommended implementation strategy

Implement a reusable C/C++ library plus an FFmpeg CLI integration layer.

**Preferred production approach:**
- Add an OCR subtitle transcoder component to the FFmpeg application/muxing orchestration.
- Decode selected DVB subtitle streams through libavcodec.
- Pass decoded subtitle events to the OCR library.
- Create output subtitle `AVStream` objects with the correct output codec/format.
- Encode or packetize text subtitle events and write them through libavformat.
- For HLS/DASH, coordinate subtitle segment and manifest generation with the relevant muxer/packager.
- For MP4, write `mov_text` packets into a normal subtitle stream.

**Filter adapter:**
- A custom `AVFilter` may be provided for visualization, preprocessing, or a supported frame-based OCR debug path.
- Do not promise that a normal filter graph can dynamically add output subtitle streams unless a concrete FFmpeg API/CLI implementation has been proven.
- If the project elects to patch FFmpeg, document ABI/API impact, build instructions, supported FFmpeg release, and maintenance strategy.

### 8.3 CLI design (proposed; syntax subject to prototype)

Illustrative live HLS command:

```bash
ffmpeg -i "udp://239.1.1.1:1234?fifo_size=..." \
  -map 0:v -map 0:a? \
  -map 0:s:m:codec_name=dvb_subtitle? \
  -c:v copy -c:a copy \
  -c:s dvb_ocr_vtt \
  -dvb_ocr_model /opt/dvb-ocr/model.engine \
  -dvb_ocr_device cuda:0 \
  -dvb_ocr_languages fra,eng \
  -f hls \
  -hls_time 4 \
  -hls_list_size 6 \
  -hls_flags delete_segments+append_list \
  -hls_segment_type mpegts \
  output.m3u8
```

The exact mapping and codec options must be validated against the implemented integration. The command above is illustrative, not a claim that `dvb_ocr_vtt` exists in upstream FFmpeg.

Illustrative offline MP4 conversion:

```bash
ffmpeg -i input.ts \
  -map 0:v? -map 0:a? -map 0:s:m:codec_name=dvb_subtitle? \
  -c:v copy -c:a copy \
  -c:s mov_text \
  -dvb_ocr_model /opt/dvb-ocr/model.engine \
  -dvb_ocr_device cuda:0 \
  output.mp4
```

If the OCR component is implemented as a separate library/CLI initially, provide an equivalent wrapper command and a documented path to native FFmpeg integration.

### 8.4 Stream selection and metadata

- Allow explicit selection by input stream index, PID, program, language, and subtitle service ID where available.
- Support mapping one DVB PID to one output text stream.
- Preserve language tags such as `fra`, `eng`, `deu`.
- Provide configurable output title and default/forced disposition.
- Never merge different languages/PIDs unless explicitly requested.
- If two PIDs carry the same language, keep them distinct by default.

---

## 9. OCR model and training requirements

### 9.1 Model strategy

Use a modular OCR pipeline:

- Optional region detector/segmenter.
- Transformer-based recognizer as the primary candidate.
- Compact CNN/CTC recognizer as a speed/robustness baseline.
- Language-aware decoding and confidence calibration.

Candidate recognizers:
- PARSeq
- SVTRv2
- ViTSTR
- CRNN/CTC baseline

Do not lock the project to a model solely by reputation. Run a reproducible benchmark on the DVB corpus and choose the best accuracy/latency/operability trade-off.

### 9.2 Dataset

Build a DVB-specific corpus from:
- Real DVB subtitle streams legally available for testing.
- Decoded bitmap compositions and corresponding manually verified transcripts.
- Synthetic images rendered with representative broadcast fonts, palettes, outlines, shadows, transparency, scaling, and compression artifacts.

Dataset should cover:
- French, English, German, Spanish, Italian and extensible additional languages.
- Accented Latin characters and punctuation.
- Upper/lowercase, digits, quotation marks, apostrophes, ellipses, dashes, currency symbols.
- White/yellow/cyan and other palette colors.
- Black outline and shadow variants.
- One- and multi-line subtitles.
- Different screen positions and font sizes.
- Italics and speaker labels.
- Low-resolution, noisy, aliased, partially transparent, and clipped glyphs.
- Multiple regions and mixed text/graphics.

Split by source/program/provider and time range, not by random image alone, to avoid train/test leakage from repeated broadcast styles or duplicate frames.

### 9.3 Annotation format

Store each sample with:
- source file identifier and hash;
- PID/service/language metadata;
- PTS and time base;
- raw decoded bitmap or region image;
- region bounding boxes;
- exact transcript;
- line breaks;
- optional styling/position labels;
- reviewer and annotation status;
- model/preprocessing version for generated labels.

### 9.4 Training and export

- PyTorch training pipeline.
- Deterministic train/validation/test splits.
- Character error rate (CER), word error rate (WER), exact-line accuracy, and per-language metrics.
- Confidence calibration metrics.
- Export to ONNX.
- Validate ONNX numerical/output equivalence.
- Build TensorRT FP16 engine.
- Optional INT8 only after accuracy calibration and validation.
- Version model artifacts and retain training configuration.
- Provide reproducible scripts and model card.

---

## 10. Timing, synchronization, and subtitle semantics

This is a critical correctness area.

- Use original decoded subtitle PTS and time base as the source of truth.
- Record display and clear semantics from the DVB decoder.
- OCR latency must not shift cue start time.
- A cue should become available when recognition completes, but its presentation timestamp remains the original subtitle start PTS.
- Handle PTS wraparound and discontinuities.
- Handle a new subtitle replacing the previous one before an explicit clear.
- Handle empty/clear compositions.
- Handle repeated bitmap with a new start time.
- Handle identical text with a changed display duration.
- Define policy when OCR completes after the live publication deadline.
- For live mode, support bounded look-ahead/latency and configurable late-cue policy.
- Ensure HLS/DASH segment boundaries do not truncate or duplicate cues.
- For offline mode, allow delayed OCR and buffering to guarantee correct final cue timing.

### 10.1 Timestamp test cases

- Normal display followed by clear.
- New display replaces old display.
- Same bitmap repeated at a later PTS.
- Clear event without recognized text.
- Missing clear event before next composition.
- PTS wraparound.
- Discontinuity/transport restart.
- Multiple subtitle PIDs with different time bases.
- Long cue crossing multiple HLS/DASH segments.
- Zero-duration or malformed event.
- End-of-file while cue remains active.

---

## 11. Real-time scheduling and multi-PID operation

- One independent state machine per input subtitle stream/PID.
- Shared GPU inference pool across PIDs.
- Batching window configurable, with a low-latency default.
- Per-PID maximum queue depth and fairness.
- Duplicate composition cache shared only when model/preprocessing and normalized image match.
- Backpressure must not block video/audio muxing indefinitely.
- Configurable overload policy:
  1. process every unique composition (default);
  2. drop duplicate/redundant OCR jobs only;
  3. mark late/failed cue explicitly in metrics;
  4. optional fail-fast mode.
- Do not silently drop a unique subtitle composition.
- CPU fallback is optional and configurable.
- Support one or more GPU devices; benchmark multi-GPU scaling rather than assuming linear speedup.

---

## 12. Error handling and resilience

- Invalid/malformed DVB composition: log and skip safely; do not crash.
- Unsupported character/script: emit best-effort text with confidence or explicit low-confidence status.
- GPU OOM: reduce batch size, retry once where safe, then use configured fallback or fail visibly.
- TensorRT engine/model mismatch: fail at startup with actionable diagnostics.
- OCR timeout: record event and apply configured late-cue policy.
- Input discontinuity: reset/rebase timeline state without corrupting subsequent cues.
- Output write failure: propagate muxer error and stop or recover according to mode.
- Live restart: support clean state reset and manifest discontinuity handling.
- Cache and queues must be bounded.
- Every error must include stream/PID and event context without dumping sensitive media content by default.

---

## 13. Configuration

Provide:
- model path and model version;
- inference backend: TensorRT / ONNX Runtime CUDA / PyTorch development / CPU;
- GPU device selection;
- precision: FP32 / FP16 / optional INT8;
- batch size and batching window;
- maximum queue depth;
- OCR confidence thresholds;
- language/model vocabulary;
- PID/stream selection;
- output format and per-stream mapping;
- cue merge/split rules;
- low-confidence policy;
- cache size and eviction policy;
- debug bitmap/cue dump;
- metrics endpoint/logging level;
- CPU fallback behavior.

Configuration should be available through CLI options and a JSON/YAML file. CLI options override config-file values. Validate all settings before starting the pipeline.

---

## 14. Performance and capacity benchmarks

Create repeatable benchmarks with:
- one, two, five, and ten subtitle PIDs;
- low, typical, and high subtitle event rates;
- repeated and unique compositions;
- 720p, 1080i, 1080p and other actual DVB canvas sizes as represented by input;
- short and long text;
- multiple languages;
- concurrent video/audio stream copy and HLS/DASH/MP4 muxing.

Measure:
- OCR p50/p95/p99 latency;
- end-to-end cue publication latency;
- unique compositions per second;
- characters per second;
- GPU utilization and VRAM;
- CPU utilization;
- host/device transfer volume;
- queue depth and queue wait;
- cache hit rate;
- dropped/late/low-confidence events;
- A/V and subtitle synchronization error;
- output muxing overhead.

Report results per GPU/model/precision/software version. Do not extrapolate from a single-PID test to ten PIDs without measurement.

---

## 15. Testing and quality assurance

### 15.1 Unit tests

- DVB event normalization.
- Palette/alpha conversion.
- Composition hashing.
- Cache correctness and eviction.
- Region extraction.
- OCR decoding and Unicode normalization.
- Confidence thresholds.
- PTS conversion and wraparound.
- Cue open/close/replace logic.
- WebVTT/SRT/TTML serialization.
- `mov_text` packet generation.
- Metadata/language mapping.

### 15.2 Integration tests

- Real MPEG-TS with one DVB subtitle PID.
- Real MPEG-TS with multiple DVB subtitle PIDs.
- HLS live output with subtitle rendition.
- DASH live output with subtitle AdaptationSet.
- MP4 output with multiple selectable subtitle tracks.
- Video/audio stream copy with subtitle conversion.
- Video/audio transcoding with subtitle conversion.
- Discontinuities and input reconnects.
- Long-running live stream.
- CUDA unavailable and CPU fallback.
- GPU OOM and inference engine mismatch.

### 15.3 Output validation

- `ffprobe` sees the expected subtitle streams, codecs, languages, and dispositions.
- HLS master playlist references each subtitle rendition correctly.
- WebVTT segments parse and cues align with media presentation time.
- DASH MPD references valid subtitle segments and timelines.
- MP4 contains selectable text subtitle tracks, not burned-in video.
- Playback tests in agreed player matrix.
- Compare cue timestamps to source DVB event timestamps.
- Automated subtitle text comparison against ground truth.

### 15.4 Player compatibility matrix

Test at minimum:
- VLC desktop;
- FFmpeg/ffprobe;
- hls.js in a supported browser;
- Shaka Player or dash.js for DASH;
- a representative mobile player;
- target OTT/STB player if supplied by customer.

Record exact versions and known limitations. Player support for WebVTT in DASH and `wvtt` in MP4 varies; do not infer support from container validity alone.

---

## 16. Security, licensing, and privacy

- Validate all media-derived dimensions and allocation sizes.
- Treat DVB bitmaps and stream metadata as untrusted input.
- Avoid unbounded image dimensions, region counts, and queue growth.
- Keep model loading restricted to configured trusted paths.
- Avoid unsafe deserialization of arbitrary model checkpoints in production.
- Record licenses for FFmpeg, model code, training data, fonts, and datasets.
- Do not redistribute broadcast samples without rights.
- Keep OCR text out of logs by default; enable only in explicit diagnostic mode.
- No network calls from the OCR library unless explicitly configured.

---

## 17. Deliverables

1. Architecture and FFmpeg integration design document.
2. C/C++ DVB subtitle event adapter.
3. Reusable OCR/transcription library API.
4. CUDA preprocessing implementation and CPU reference.
5. Training dataset tooling and annotation schema.
6. PyTorch training code and reproducible configuration.
7. ONNX export and validation scripts.
8. TensorRT engine build/runtime support.
9. Subtitle timeline and cue reconstruction engine.
10. WebVTT/SRT output.
11. TTML/IMSC output if selected in the compatibility review.
12. MP4 `mov_text` output.
13. HLS and DASH muxing/packaging integration.
14. FFmpeg-style CLI integration and examples.
15. Automated unit/integration/performance test suites.
16. Sample input corpus manifest and ground-truth annotations where redistribution is permitted.
17. Documentation, build scripts, Dockerfile, and deployment guide.
18. Benchmark report for target NVIDIA GPUs.
19. 24-hour soak-test report.

---

## 18. Phased implementation plan

### Phase 0 — FFmpeg feasibility spike

**Purpose:** prove the stream/muxing architecture before investing in model training.

Tasks:
- Pin a supported FFmpeg release/build.
- Inspect the DVB subtitle decoder output and timing semantics.
- Build a small C/C++ program that demuxes MPEG-TS and receives decoded DVB subtitle events.
- Convert a manually supplied transcript into WebVTT and `mov_text`.
- Prove that the integration can create actual output subtitle streams.
- Test HLS, DASH, and MP4 muxer compatibility.
- Decide whether to patch FFmpeg CLI/muxing, build a companion packager, or use another native integration boundary.

**Exit criteria:** working prototype produces a selectable MP4 text subtitle track and an HLS WebVTT rendition from a synthetic/manual transcript, with correct timestamps.

### Phase 1 — CPU end-to-end baseline

- Decode DVB subtitle compositions.
- Export bitmap samples and event JSON.
- Implement timeline state machine.
- Use a baseline OCR engine/model.
- Write WebVTT/SRT and MP4 `mov_text`.
- Establish ground-truth corpus and metrics.

**Exit criteria:** correct event timing and valid outputs for a representative single-PID corpus.

### Phase 2 — DVB-specific OCR model

- Implement data extraction and annotation workflow.
- Generate synthetic DVB-like samples.
- Train and benchmark PARSeq, SVTRv2, ViTSTR, and compact baseline.
- Add confidence calibration and multilingual evaluation.

**Exit criteria:** selected model meets agreed CER/WER and confidence requirements on a held-out provider/source split.

### Phase 3 — GPU acceleration

- CUDA preprocessing.
- ONNX export.
- TensorRT FP16 engine.
- Batched multi-PID inference.
- Composition cache and queue scheduler.
- GPU/CPU fallback and observability.

**Exit criteria:** meet the initial single-GPU latency and multi-PID throughput targets on the benchmark corpus.

### Phase 4 — Live HLS and DASH

- HLS subtitle rendition and master playlist integration.
- DASH text AdaptationSet and live MPD updates.
- Segment-boundary cue handling.
- Discontinuity/restart handling.
- Player compatibility testing.

**Exit criteria:** stable live output with synchronized subtitle playback and no lost events in the defined soak test.

### Phase 5 — Production hardening

- Multiple GPU workers where useful.
- 24-hour and extended soak tests.
- Fault injection, queue overload, GPU OOM, reconnects.
- Packaging, deployment, documentation, and release process.

**Exit criteria:** all release acceptance criteria pass and limitations are documented.

---

## 19. Acceptance criteria

The release is accepted when all of the following are true:

1. It reads DVB subtitle streams from MPEG-TS using FFmpeg decoding.
2. It processes multiple selected DVB subtitle PIDs concurrently.
3. It emits WebVTT sidecars with correct language and source timing.
4. It produces HLS subtitle renditions correctly declared in the master playlist.
5. It produces DASH text subtitle AdaptationSets for the agreed profile/player targets.
6. It creates MP4 files with real selectable `mov_text` subtitle tracks.
7. Video/audio can be stream-copied when compatible.
8. Subtitle timing remains within the agreed tolerance against source DVB events.
9. OCR quality meets agreed held-out corpus targets.
10. Live latency and throughput meet the benchmark targets on the specified hardware.
11. Queue/cache memory remains bounded.
12. GPU failure, malformed input, and discontinuities are handled predictably.
13. Logs and metrics expose per-PID processing health.
14. Automated tests and the 24-hour soak test pass.
15. The implementation documents the exact FFmpeg integration point and does not misrepresent a burn-in filter as subtitle-stream generation.

---

## 20. Open technical decisions

Resolve these during Phase 0/1:

- Exact FFmpeg release and whether a maintained patch is acceptable.
- Native FFmpeg CLI extension versus companion libavformat packager.
- HLS packaging mode: MPEG-TS media segments with WebVTT subtitles, or fMP4 workflow where applicable.
- DASH subtitle format: WebVTT, TTML/IMSC, or both.
- MP4 text format: `mov_text` baseline; `wvtt` only if target muxers/players support it.
- Whether DVB subtitle position and styling must be preserved or text-only is sufficient.
- Required languages/scripts beyond Latin.
- Confidence threshold and low-confidence behavior.
- Whether a low-confidence cue should be omitted, emitted with a diagnostic marker, or routed to review.
- Maximum PID count, event rate, latency budget, and target GPU.
- Whether original bitmap DVB tracks should also be retained in outputs.

---

## 21. Recommended initial engineering decisions

Unless requirements dictate otherwise:

- Use FFmpeg/libavformat + libavcodec for demuxing and DVB subtitle decoding.
- Implement the core as a reusable C++ library with a stable event API.
- Use a custom FFmpeg CLI/muxing integration for genuine subtitle stream creation; do not rely on a video-only AVFilter to create subtitle tracks.
- Use PARSeq as the first Transformer candidate, benchmarked against SVTRv2 and a compact CTC baseline.
- Use a lightweight region detector only if needed; start with DVB-aware geometry/connected-component segmentation.
- Train in PyTorch; deploy with ONNX and TensorRT FP16.
- Use WebVTT for HLS sidecar subtitle renditions.
- Support WebVTT and/or TTML/IMSC for DASH after player compatibility testing.
- Use `mov_text` for conventional MP4 subtitle tracks.
- Preserve original PTS and maintain an independent timeline per PID.
- Cache OCR by normalized bitmap hash and model/preprocessing version.
- Keep an optional original DVB subtitle stream in archive outputs when requested, as a fidelity fallback.

---

## 22. Definition of done

The project is not done when OCR recognizes a few subtitle screenshots. It is done when a real MPEG-TS input containing multiple DVB subtitle PIDs can be processed continuously or offline, with source-synchronized text subtitle streams correctly packaged as HLS, DASH, and selectable MP4 tracks, with measured recognition quality, bounded resource usage, documented player compatibility, and reproducible builds.
