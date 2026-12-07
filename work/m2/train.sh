#!/bin/bash
# M2 PARSeq English fine-tune (dvbsub2). GPU-lock protocol (see HANDOFF):
#  1. if /dd2/andrei/dvbsub/.gpulock exists -> sibling project holds the cards: wait.
#  2. claim /dd2/andrei/dvbsub2/.gpulock, train on BOTH RTX 3090s, delete claim after.
set -u
cd /dd2/andrei/dvbsub2/third_party/parseq

while [ -e /dd2/andrei/dvbsub/.gpulock ]; do
    echo "$(date +%T) gpulock held by sibling, waiting 60s"
    sleep 60
done
trap 'rm -f /dd2/andrei/dvbsub2/.gpulock; echo gpulock released' EXIT
touch /dd2/andrei/dvbsub2/.gpulock

# NOTE: no `exec` here — exec replaces the shell and kills the EXIT trap,
# which would strand the gpulock claim.
/dd2/andrei/dvbsub2/.venv-parseq/bin/python train.py \
    model=parseq \
    charset=eng96 \
    model.max_label_length=48 \
    model.batch_size=128 \
    model.lr=1e-4 \
    data.root_dir=/dd2/andrei/dvbsub2/work/m2/data \
    data.train_dir=subs \
    data.remove_whitespace=false \
    trainer.devices=2 \
    trainer.max_epochs=200 \
    trainer.val_check_interval=70 \
    pretrained=/dd2/andrei/dvbsub2/third_party/parseq/outputs/parseq/2026-12-05_07-12-11/checkpoints/last.ckpt
