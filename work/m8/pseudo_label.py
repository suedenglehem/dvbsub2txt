"""Pseudo-label new DVB-SUB tiles with the champion CRNN checkpoint.

Enumerates per-rect tiles exactly like work/m2/eval_crnn.py (tight-bbox
crop from .idx/.pal), runs the CRNN, CTC greedy-decodes each rect, and
records a per-rect CONFIDENCE = mean softmax prob over the emitted
(non-blank, non-repeat) steps. Output TSV:
    relpath<TAB>pts_s<TAB>text<TAB>conf
relpath = pid.../evtNNN_rR (tile base name), one row per rect.

Usage: pseudo_label.py <crnn.pt> <real_dir> <out.tsv>
"""
import json
import sys
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, "/dd2/andrei/dvbsub/python/models")

import data as D  # noqa: E402
from crnn import CRNN  # noqa: E402


def load_crnn(ckpt_path):
    ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    vocab = ckpt["vocab"]
    img_h = ckpt.get("img_h", 48)
    model = CRNN(vocab, img_h=img_h)
    sd = ckpt.get("model", ckpt.get("state_dict", ckpt))
    model.load_state_dict(sd)
    model.eval()
    return model, vocab, img_h


def crop_tensor(idx_path, pal_path, img_h, w, h):
    idx = np.fromfile(idx_path, dtype=np.uint8)
    if idx.size < w * h:
        idx = np.pad(idx, (0, w * h - idx.size))
    idx = idx[:w * h].reshape(h, w)
    pal = open(pal_path, "rb").read()
    luma = D.pal_to_luma(pal)[idx].astype(np.uint8)
    box = D.crop_text_bbox(idx)
    if not box:
        return None
    crop = luma[box[1]: box[3], box[0]: box[2]]
    if crop.shape[0] < 2 or crop.shape[1] < 2:
        return None
    return D.luma_to_tensor(crop, img_h, train=False, rng=None)


def collate(ts):
    wmax = max(t.shape[2] for t in ts)
    x = torch.full((len(ts), 1, ts[0].shape[1], wmax), -1.0)
    for i, t in enumerate(ts):
        x[i, :, :, : t.shape[2]] = t
    return x


@torch.no_grad()
def decode_conf(model, x, vocab):
    logits = model(x)                                  # (n,T,C)
    prob = logits.softmax(-1)
    idx = prob.argmax(-1)
    blank = len(vocab)
    out = []
    for n in range(idx.shape[0]):
        s, ps, prev = [], [], -1
        for t in range(idx.shape[1]):
            c = int(idx[n, t])
            if c != blank and c != prev:
                s.append(vocab[c])
                ps.append(float(prob[n, t, c]))
            prev = c
        out.append(("".join(s), float(np.mean(ps)) if ps else 0.0))
    return out


def main():
    ckpt, real_dir, outp = sys.argv[1], sys.argv[2], sys.argv[3]
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model, vocab, img_h = load_crnn(ckpt)
    model.to(device)
    rows = 0
    with open(outp, "w", encoding="utf-8") as f:
        for pj in sorted(Path(real_dir).glob("pid*/events.jsonl")):
            d = pj.parent
            for line in open(pj):
                ev = json.loads(line)
                ts, names = [], []
                for rb in ev.get("rb", []):
                    ip = d / f"evt{ev['evt']:03d}_r{rb['r']}.idx"
                    pp = d / f"evt{ev['evt']:03d}_r{rb['r']}.pal"
                    if not ip.exists():
                        continue
                    t = crop_tensor(str(ip), str(pp), img_h, rb["w"], rb["h"])
                    if t is None:
                        continue
                    ts.append(t)
                    names.append(f"{d.name}/evt{ev['evt']:03d}_r{rb['r']}")
                if not ts:
                    continue
                res = decode_conf(model, collate(ts).to(device), vocab)
                for name, (txt, conf) in zip(names, res):
                    f.write(f"{name}\t{ev['pts_s']:.3f}\t{txt}\t{conf:.4f}\n")
                    rows += 1
    print(f"{real_dir}: {rows} rect rows -> {outp}")


main()
