"""Score CRNN checkpoint on the SAME real tiles + scoring as eval_parseq.py.

Apples-to-apples M2 comparison: identical tile set (samples/real/<x>/pid*/
events.jsonl), identical final-event selection (prefix rule k=max(4,len-3)),
identical pts-matched CER. Only the recognizer differs.

Usage: eval_crnn.py <crnn.pt> <real_dir> [gt.tsv]
  e.g.  eval_crnn.py /dd2/andrei/dvbsub/runs/crnn_stage2en.pt \
        /dd2/andrei/dvbsub/samples/real/UK_E4 gt_UK_E4_ho.tsv
"""
import json
import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from torchvision import transforms as T

sys.path.insert(0, "/dd2/andrei/dvbsub/python/models")
sys.path.insert(0, "/dd2/andrei/dvbsub2/third_party/parseq")

import data as D  # noqa: E402
from crnn import CRNN  # noqa: E402

MAXLEN = 48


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
    t = D.luma_to_tensor(crop, img_h, train=False, rng=None)
    return t  # (1,H,W)


@torch.no_grad()
def decode(model, x, vocab):
    # x: (n,1,H,W) -> logits (n, T, C)
    logits = model(x)
    idx = logits.argmax(2)
    blank = len(vocab)  # CTC blank index
    out = []
    for row in idx:
        s, prev = [], -1
        for c in row.tolist():
            if c != blank and c != prev:
                s.append(vocab[c])
            prev = c
        out.append("".join(s))
    return out


def collate(ts):
    """Pad width to max (black = -1.0 normalized), like sibling collate."""
    wmax = max(t.shape[2] for t in ts)
    x = torch.full((len(ts), 1, ts[0].shape[1], wmax), -1.0)
    for i, t in enumerate(ts):
        x[i, :, :, : t.shape[2]] = t
    return x


def main():
    ckpt, real_dir = sys.argv[1], sys.argv[2]
    gt_path = sys.argv[3] if len(sys.argv) > 3 else None
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model, vocab, img_h = load_crnn(ckpt)
    model.to(device)

    events = []
    for pj in sorted(Path(real_dir).glob("pid*/events.jsonl")):
        d = pj.parent
        for line in open(pj):
            ev = json.loads(line)
            ts = []
            for rb in ev.get("rb", []):
                ip = d / f"evt{ev['evt']:03d}_r{rb['r']}.idx"
                pp = d / f"evt{ev['evt']:03d}_r{rb['r']}.pal"
                if not ip.exists():
                    continue
                t = crop_tensor(str(ip), str(pp), img_h, rb["w"], rb["h"])
                if t is not None:
                    ts.append(t)
            texts = decode(model, collate(ts).to(device), vocab) if ts else []
            events.append((d.name, ev["pts_s"], " ".join(texts)))

    for pid, pts, t in events:
        print(f"{pid}\t{pts:.3f}\t{t}")
    if gt_path:
        score(events, gt_path)


def score(events, gt_path):
    gt = []
    for line in open(gt_path, encoding="utf-8"):
        p = line.rstrip("\n").split("\t")
        if len(p) >= 4:
            gt.append((float(p[2]), p[3].replace("\\N", " ")))
    gt.sort()
    hyps = [(p, t.replace("\\N", " ")) for _, p, t in events]
    gevents = []
    for pts, txt in gt:
        if gevents and abs(pts - gevents[-1][0]) < 0.02:
            gevents[-1][1].append(txt)
        else:
            gevents.append([pts, [txt]])
    # engine pending-buffer final selection (mirrors vf_dvbsub2text.c)
    finals = []
    pend = None
    for pts, t in hyps:
        if not t:
            if pend:
                finals.append(pend)
                pend = None
            continue
        if pend is None:
            pend = (pts, t)
            continue
        k = max(4, len(pend[1]) - 3)
        if len(t) > len(pend[1]) and t[:k] == pend[1][:k]:
            pend = (pts, t)
        else:
            finals.append(pend)
            pend = (pts, t)
    if pend:
        finals.append(pend)
    if not finals or not gevents:
        print("empty", len(finals), len(gevents))
        return
    offset = 0.0
    used, err, tot, la_n, la_d = set(), 0, 0, 0, 0
    for pts, lines in gevents:
        target = pts - offset
        best, bi = None, -1
        for i, (hp, ht) in enumerate(finals):
            if i in used:
                continue
            dd = abs(hp - target)
            if best is None or dd < best:
                best, bi = dd, i
        if best is None or best > 1.0:
            continue
        used.add(bi)
        ref = " ".join(lines)
        hyp = finals[bi][1]
        la_d += 1
        la_n += ref == hyp
        prev = list(range(len(hyp) + 1))
        for ca in ref:
            cur = [prev[0] + 1]
            for cj, cb in enumerate(hyp, 1):
                cur.append(min(prev[cj] + 1, cur[cj - 1] + 1, prev[cj - 1] + (ca != cb)))
            prev = cur
        err += prev[-1]
        tot += len(ref)
    print(f"events: gt={len(gevents)} hyp_finals={len(finals)} matched={len(used)} "
          f"CER={err / max(tot, 1):.4f} line-acc={la_n}/{la_d}")


main()
