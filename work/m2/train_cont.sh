#!/bin/bash
# M2 PARSeq continuation: 400 epochs, weights-only init from epoch=199 ckpt
# (fresh OneCycleLR; same no-ckpt_path rationale as train.sh).
# GPU-lock protocol: wait for sibling lock, claim ours, release on exit.
set -u
cd /dd2/andrei/dvbsub2/third_party/parseq

while [ -e /dd2/andrei/dvbsub/.gpulock ]; do
    echo "$(date +%T) gpulock held by sibling, waiting 60s"
    sleep 60
done
trap 'rm -f /dd2/andrei/dvbsub2/.gpulock; echo gpulock released' EXIT
touch /dd2/andrei/dvbsub2/.gpulock

# no `exec`: keep the EXIT trap alive.
# strata-host (pid 1233702, 84 GB RSS) + sibling on GPU1 squeeze host RAM: DDP
# spawn gets OOM-killed. Use the two free cards 0,2 with SINGLE process each
# (devices=1 on GPU 0; second run on GPU 2 launched separately if RAM frees).
CUDA_VISIBLE_DEVICES=0 /dd2/andrei/dvbsub2/.venv-parseq/bin/python train.py \
    model=parseq \
    charset=eng96 \
    model.max_label_length=48 \
    model.batch_size=128 \
    model.lr=1e-4 \
    data.root_dir=/dd2/andrei/dvbsub2/work/m2/data \
    data.train_dir=subs \
    data.remove_whitespace=false \
    trainer.devices=1 \
    trainer.max_epochs=400 \
    trainer.val_check_interval=70 \
    pretrained="'/dd2/andrei/dvbsub2/third_party/parseq/outputs/parseq/2026-12-05_07-55-56/checkpoints/epoch=199-step=13965-val_accuracy=41.5832-val_NED=80.4004.ckpt'"
