#!/bin/bash
# PP-OCRv4 rec fine-tune on tile corpus — gpulock skill protocol
# (global CLAUDE.md rule): acquire /dd2/andrei/.trainig_is_on via the
# gpulock skill's lock.sh BEFORE GPU training; RELEASE with the nonce on
# exit — always, including on failure (trap). CPU-only runs take no lock.
set -e
cd /dd2/andrei/dvbsub2/third_party/PaddleOCR

LOCK=/home/andrei/.claude/skills/gpulock/lock.sh
OUT=$("$LOCK" acquire)
case "$OUT" in
  ACQUIRED*|TAKEOVER*|STALE*) NONCE=${OUT##*nonce=} ;;
  *) echo "gpulock: $OUT"; exit 2 ;;
esac
[ -n "$NONCE" ] || { echo "gpulock: no nonce parsed"; exit 2; }
echo "gpulock: $OUT"

# Stamp refresher for long runs (>5h): re-acquire every 4h so our lock
# never looks stale to other instances.
( while true; do sleep 14400; "$LOCK" acquire >/dev/null 2>&1 || true; done ) &
REF_PID=$!
trap '"$LOCK" release "$NONCE" >/dev/null; kill "$REF_PID" 2>/dev/null || true' EXIT INT TERM

export LD_LIBRARY_PATH=/dd2/andrei/dvbsub2/.venv-paddle/lib/python3.12/site-packages/nvidia/cudnn/lib:${LD_LIBRARY_PATH:-}
# GPU mapping gotcha (verified 2026-12-06): CUDA ordinals are FASTEST_FIRST
# here — paddle enumerates 0=3090, 1=3090, 2=3080 Ti (nvidia-smi indices are
# 0=3090, 1=3080 Ti, 2=3090). paddle.distributed.launch --gpus takes CUDA
# ordinals, so the two 3090s are "0,1". Do NOT set FLAGS_selected_gpus
# (it indexes the full device list and lands workers on the 3080 Ti).
# auto_growth: don't preallocate 95% of the card at init (paddle 2.6 default
# prealloc OOMs when a sibling transiently occupies part of the card)
export FLAGS_allocator_strategy=auto_growth
/dd2/andrei/dvbsub2/.venv-paddle/bin/python -m paddle.distributed.launch \
  --gpus "0,1" tools/train.py -c /dd2/andrei/dvbsub2/work/m7/pocv4_tile2.yml \
  2>&1 | tee /dd2/andrei/dvbsub2/work/m7/train2.log
exit ${PIPESTATUS[0]}
