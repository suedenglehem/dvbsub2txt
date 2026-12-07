#!/bin/bash
# Post-training scoring pipeline: export inference model from best_accuracy,
# score on the 4 _ho sets with dict_97.txt. Run AFTER train.sh completes.
set -e
cd /dd2/andrei/dvbsub2/third_party/PaddleOCR
export LD_LIBRARY_PATH=/dd2/andrei/dvbsub2/.venv-paddle/lib/python3.12/site-packages/nvidia/cudnn/lib:${LD_LIBRARY_PATH:-}

/dd2/andrei/dvbsub2/.venv-paddle/bin/python tools/export_model.py \
  -c /dd2/andrei/dvbsub2/work/m7/pocv4_tile2.yml \
  -o Global.pretrained_model=/dd2/andrei/dvbsub2/work/m7/out2/best_accuracy \
     Global.save_inference_dir=/dd2/andrei/dvbsub2/work/m7/out2/infer 2>&1 | tail -2

for x in UK_E4 u1 u2 BBCParliament; do
  echo "== $x"
  /dd2/andrei/dvbsub2/.venv-paddle/bin/python -I /dd2/andrei/dvbsub2/work/m7/eval_paddle.py \
    /dd2/andrei/dvbsub2/work/m7/out2/infer \
    /dd2/andrei/dvbsub2/work/m7/dict_97.txt \
    /dd2/andrei/dvbsub/samples/real/$x \
    /dd2/andrei/dvbsub/samples/real/gt_${x}_ho.tsv 2>/dev/null | tail -1
done
