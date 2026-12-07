#!/bin/bash
# test.sh — run BOTH dvbsub2text engines (PP-OCRv4 + CRNN) on a FILE
# (MPEG-TS input) and transcode to MP4 with the subtitles BURNED IN.
#
# Usage:  ./test.sh <input.ts> <output.mp4>
# Outputs: <output>_ppocrv4.mp4  <output>_crnn.mp4
#          (sidecar .vtt kept next to each)
#
# Two steps per engine:
#   1) dvbsub2text filter -> WebVTT sidecar (OCR of the DVB-SUB bitmaps)
#   2) subtitles= (libass) burns the sidecar onto the video
set -e
IN=$1
OUT=$2
[ -f "$IN" ] || { echo "input not found: $IN" >&2; exit 1; }
[ -n "$OUT" ] || { echo "usage: $0 <input.ts> <output.mp4>" >&2; exit 1; }
BASE=${OUT%.mp4}

FFWT=/dd2/andrei/dvbsub2/third_party/ffwt
ORT=/dd2/andrei/dvbsub2/third_party/ort/nuget-gpu/pkg/runtimes/linux-x64/native
CUDNN=/dd2/andrei/dvbsub2/.venv-parseq/lib/python3.12/site-packages/nvidia/cudnn/lib
export LD_LIBRARY_PATH=$ORT:/usr/local/cuda-12.8/lib64:$CUDNN:\
$FFWT/libavutil:$FFWT/libavfilter:$FFWT/libavcodec:$FFWT/libavformat:\
$FFWT/libavdevice:$FFWT/libswscale:$FFWT/libswresample

PPV4=/dd2/andrei/dvbsub2/work/m7/onnx/ppocrv4_rec.onnx
PPV4_VOCAB=/dd2/andrei/dvbsub2/work/m7/vocab_ppocrv4_en.txt
CRNN=/dd2/andrei/dvbsub2/work/m1/crnn_stage2en.onnx
CRNN_VOCAB=/dd2/andrei/dvbsub2/work/m1/vocab.txt
CRNN_CHARSET=/dd2/andrei/dvbsub/runs/charset_eng.txt

# engine -> filter args: PP-OCRv4 on GPU (fastest 3090 = ordinal 0);
# CRNN on CPU EP (width buckets load there; keeps the GPUs free).
declare -A ARGS=(
  [ppocrv4]="model=$PPV4:vocab=$PPV4_VOCAB:cuda=1:cuda_device=0"
  [crnn]="model=$CRNN:vocab=$CRNN_VOCAB:charset=$CRNN_CHARSET:cuda=0"
)

# Stream-start delta: the subtitle stream starts after the video stream in
# broadcast TS files; cues stamped from the subtitle start render that much
# early against the video. Carry the delta as MKV track delay.
VID_S=$($FFWT/ffprobe -v error -select_streams v:0 -show_entries stream=start_time -of default=nw=1:nk=1 "$IN" | head -1)
SUB_S=$($FFWT/ffprobe -v error -select_streams s:0 -show_entries stream=start_time -of default=nw=1:nk=1 "$IN" | head -1)
DELTA=$(python3 -I -c "print(f'{${SUB_S:-0}-${VID_S:-0:.6f}:.6f}')")

for eng in ppocrv4 crnn; do
  VTT=${BASE}_${eng}.vtt
  MP4=${BASE}_${eng}.mp4
  echo "== $eng: OCR -> $VTT (+${DELTA}s stream-start shift)"
  $FFWT/ffmpeg -hide_banner -y -i "$IN" \
    -filter_complex "[0:s]dvbsub2text=${ARGS[$eng]}[dsub]" \
    -map "[dsub]" -f webvtt "${VTT}.raw"
  # Sidecar cues are stamped from the SUBTITLE stream start; the burned-in
  # video timeline starts at the VIDEO stream start. Shift every cue
  # timestamp by (subtitle_start - video_start) so cues align to the video.
  python3 -I - "$VTT.raw" "$DELTA" "$VTT" <<'EOF'
import re, sys
inp, delta, out = sys.argv[1], float(sys.argv[2]), sys.argv[3]
TS = re.compile(r"\d+:\d+(?::\d+)?(?:\.\d+)?")
def shift_ts(ts):
    f = ts.split(":")
    if len(f) == 3:
        t = int(f[0]) * 3600 + int(f[1]) * 60 + float(f[2])
    else:
        t = int(f[0]) * 60 + float(f[1])
    t = max(t + delta, 0.0)
    return f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{t % 60:06.3f}"
with open(inp, encoding="utf-8") as fi, open(out, "w", encoding="utf-8") as fo:
    for line in fi:
        if "-->" in line:
            a, b = line.split("-->", 1)
            a = TS.sub(lambda m: shift_ts(m.group(0)), a)
            b = TS.sub(lambda m: shift_ts(m.group(0)), b)
            fo.write(f"{a}-->{b}")
        else:
            fo.write(line)
EOF
  rm -f "${VTT}.raw"
  echo "== $eng: burn-in -> $MP4"
  $FFWT/ffmpeg -hide_banner -y -i "$IN" \
    -vf "subtitles=${VTT}" \
    -c:v libx264 -preset medium -crf 23 -c:a copy \
    -f mp4 "$MP4"
done
echo "DONE: $BASE\_ppocrv4.mp4 $BASE\_crnn.mp4"
