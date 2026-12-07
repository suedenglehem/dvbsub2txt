#!/bin/bash
# Dual-engine filter parity: run vf_dvbsub2text (worktree build) over the 4
# real TS with BOTH engines (ppocrv4 champion + CRNN), score VTT vs gt_*_ho
# with work/m1/score_vtt.py. Inference-only: no gpulock needed.
set -e
FFWT=/dd2/andrei/dvbsub2/third_party/ffwt
ORT=/dd2/andrei/dvbsub2/third_party/ort/nuget-gpu/pkg/runtimes/linux-x64/native
WT=/dd2/andrei/dvbsub2/third_party/ffwt
export LD_LIBRARY_PATH=$ORT:/usr/local/cuda-12.8/lib64:/dd2/andrei/dvbsub2/.venv-parseq/lib/python3.12/site-packages/nvidia/cudnn/lib:$WT/libavutil:$WT/libavfilter:$WT/libavcodec:$WT/libavformat:$WT/libavdevice:$WT/libswscale:$WT/libswresample
PPV4=/dd2/andrei/dvbsub2/work/m7/onnx/ppocrv4_rec.onnx
PPV4_VOCAB=/dd2/andrei/dvbsub2/work/m7/vocab_ppocrv4_en.txt
CRNN=/dd2/andrei/dvbsub2/work/m1/crnn_stage2en.onnx
CRNN_VOCAB=/dd2/andrei/dvbsub2/work/m1/vocab.txt
CRNN_CHARSET=/dd2/andrei/dvbsub/runs/charset_eng.txt
OUT=/dd2/andrei/dvbsub2/work/m7/onnx
declare -A TS=([UK_E4]=UK_E4.ts [u1]=1.ts [u2]=2.ts [BBCParliament]=BBCParliament.ts)
for x in UK_E4 u1 u2 BBCParliament; do
  for eng in ppocrv4 crnn; do
    if [ "$eng" = ppocrv4 ]; then
        ARGS="model=$PPV4:vocab=$PPV4_VOCAB"
    else
        ARGS="model=$CRNN:vocab=$CRNN_VOCAB:charset=$CRNN_CHARSET"
    fi
    $FFWT/ffmpeg -hide_banner -y -i /dd2/andrei/dvbsub/samples/ts/${TS[$x]} \
      -filter_complex "[0:s]dvbsub2text=$ARGS:cuda=1[dvbsub2text:default]" \
      -map "[dvbsub2text:default]" -f webvtt $OUT/${x}_${eng}.vtt 2>$OUT/${x}_${eng}.log
    echo "== $x $eng"
    tail -1 $OUT/${x}_${eng}.log >/dev/null
    grep -c "cue pts" $OUT/${x}_${eng}.log >/dev/null || true
    python3 -I /dd2/andrei/dvbsub2/work/m1/score_vtt.py $OUT/${x}_${eng}.vtt \
      /dd2/andrei/dvbsub/samples/real/gt_${x}_ho.tsv
  done
done
