#!/bin/bash
# M6 player matrix re-run with BOTH engines (ppocrv4 + crnn): regenerate the
# canonical 60 s UK_E4 media (HLS webvtt, DASH ttml/stpp, DASH mov_text/tx3e)
# per engine under eng_<eng>/, build per-engine pages, serve, run Playwright.
# Inference-only: no gpulock needed.
set -e
ROOT=/dd2/andrei/dvbsub2/work/m6_players
FFWT=/dd2/andrei/dvbsub2/third_party/ffwt
ORT=/dd2/andrei/dvbsub2/third_party/ort/nuget-gpu/pkg/runtimes/linux-x64/native
export LD_LIBRARY_PATH=$ORT:/usr/local/cuda-12.8/lib64:/dd2/andrei/dvbsub2/.venv-parseq/lib/python3.12/site-packages/nvidia/cudnn/lib:$FFWT/libavutil:$FFWT/libavfilter:$FFWT/libavcodec:$FFWT/libavformat:$FFWT/libavdevice:$FFWT/libswscale:$FFWT/libswresample
PPV4=/dd2/andrei/dvbsub2/work/m7/onnx/ppocrv4_rec.onnx
PPV4_VOCAB=/dd2/andrei/dvbsub2/work/m7/vocab_ppocrv4_en.txt
CRNN=/dd2/andrei/dvbsub2/work/m1/crnn_stage2en.onnx
CRNN_VOCAB=/dd2/andrei/dvbsub2/work/m1/vocab.txt
CRNN_CHARSET=/dd2/andrei/dvbsub/runs/charset_eng.txt
TS=/dd2/andrei/dvbsub/samples/ts/UK_E4.ts

for eng in ppocrv4 crnn; do
  if [ "$eng" = ppocrv4 ]; then ARGS="model=$PPV4:vocab=$PPV4_VOCAB";
  else ARGS="model=$CRNN:vocab=$CRNN_VOCAB:charset=$CRNN_CHARSET"; fi
  D=$ROOT/eng_$eng
  rm -rf $D
  mkdir -p $D/hls $D/dash_stld $D/dash_tx3e
  # HLS webvtt
  $FFWT/ffmpeg -hide_banner -y -t 20 -i $TS \
    -filter_complex "[0:s]dvbsub2text=$ARGS:cuda=1[dvbsub2text:default]" \
    -map 0:v -map 0:a:0 -map "[dvbsub2text:default]" \
    -c:v libx264 -preset ultrafast -b:v 1500k -c:a aac -b:a 128k \
    -c:s webvtt -f hls -hls_time 4 -hls_list_size 0 \
    -var_stream_map "v:0,a:0,s:0,name:prog,sname:sub,sgroup:subs" \
    -master_pl_name master.m3u8 "$D/hls/%v.m3u8" >$D/hls.log 2>&1
  # DASH TTML (stpp) — canonical dash_stld text stream is a 12 s slice
  # (2 text segments). The subtitle stream ignores -t (it outruns video/audio
  # EOF), so a -t 12 slice ran the full file (141 segments -> Shaka flood).
  # -shortest stops muxing at the video end; -t 13 (not 12) so the final
  # cue window (9.855-12.855) closes before the stop -> EOF flush writes
  # the last text chunk. Result: 2 text chunks, identical to canonical.
  $FFWT/ffmpeg -hide_banner -y -t 13 -i $TS \
    -filter_complex "[0:s]dvbsub2text=$ARGS:cuda=1[dvbsub2text:default]" \
    -map 0:v -map 0:a:0 -map "[dvbsub2text:default]" \
    -c:v libx264 -preset ultrafast -b:v 1500k -c:a aac -b:a 128k \
    -metadata:s:s:0 language=eng -c:s ttml -shortest -f dash -seg_duration 4 \
    -use_timeline 0 -use_template 0 $D/dash_stld/manifest.mpd >$D/dash_stld.log 2>&1
  # DASH mov_text (tx3e)
  $FFWT/ffmpeg -hide_banner -y -t 48 -i $TS \
    -filter_complex "[0:s]dvbsub2text=$ARGS:cuda=1[dvbsub2text:default]" \
    -map 0:v -map 0:a:0 -map "[dvbsub2text:default]" \
    -c:v libx264 -preset ultrafast -b:v 1500k -c:a aac -b:a 128k \
    -metadata:s:s:0 language=eng -c:s mov_text -shortest -f dash -seg_duration 4 \
    -use_timeline 0 -use_template 0 $D/dash_tx3e/manifest.mpd >$D/dash_tx3e.log 2>&1
  # per-engine pages
  rm -rf $ROOT/pages_$eng
  cp -r $ROOT/pages $ROOT/pages_$eng
  sed -i "s|\"/hls/|\"/eng_$eng/hls/|g; s|\"/dash_stld/|\"/eng_$eng/dash_stld/|g; s|\"/dash_tx3e/|\"/eng_$eng/dash_tx3e/|g" $ROOT/pages_$eng/*.html
done

# serve + run harness per engine
(cd $ROOT && python3 -m http.server 8123 >/dev/null 2>&1 & echo $! >$ROOT/.srv.pid)
sleep 2
for eng in ppocrv4 crnn; do
  sed "s|/pages/|/pages_$eng/|; s|results.json|results_$eng.json|" $ROOT/run.mjs >$ROOT/run_$eng.mjs
  (cd $ROOT && node run_$eng.mjs)
done
kill $(cat $ROOT/.srv.pid) 2>/dev/null || true
echo DONE
