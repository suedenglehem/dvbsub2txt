r"""Score PARSeq checkpoint on real DVB-SUB tiles (held-out ground truth).

Mirrors the sibling pipeline: per-rect predictions from samples/real/<x>/pid*/
events.jsonl tiles, joined with \N per event (pts grouping), scored against
gt_*.tsv (lang \t pid \t pts \t text) with CER.

Usage: eval_parseq.py <parseq.ckpt> <real_dir> [gt.tsv]
  real_dir: /dd2/andrei/dvbsub/samples/real/<u1|u2|UK_E4|BBCParliament>
  gt.tsv:   /dd2/andrei/dvbsub/samples/real/gt_<x>.tsv (default derived)

Labels are compared with \N normalized to spaces on both sides (single-line
captions, same normalization as the LMDB training labels).
"""
import io
import json
import sys
from pathlib import Path

import lmdb
import numpy as np
import torch
from PIL import Image

sys.path.insert(0, "/dd2/andrei/dvbsub/python/models")
sys.path.insert(0, "/dd2/andrei/dvbsub2/third_party/parseq")

import data as D  # noqa: E402
from strhub.models.utils import create_model  # noqa: E402
from torchvision import transforms as T

CHARSET = ("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
           "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~£–")
IMG = (32, 128)
MAXLEN = 48


def load_parseq(ckpt_path):
    ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    sd = ckpt["state_dict"] if "state_dict" in ckpt else ckpt
    # keys are already system-relative ("model.*"); do not strip
    model = create_model(
        "parseq",
        pretrained=False,
        charset_train=CHARSET,
        charset_test=CHARSET,
        max_label_length=MAXLEN,
        img_size=list(IMG),
        resolve_conf=True,
    )
    model.load_state_dict(sd, strict=False)
    model.eval()
    return model


TRANSFORM = T.Compose([
    T.Resize(IMG, T.InterpolationMode.BICUBIC),
    T.ToTensor(),
    T.Normalize(0.5, 0.5),
])


def crop_tensor(idx_path, pal_path, w, h):
    idx = np.fromfile(idx_path, dtype=np.uint8)
    if idx.size < w * h:
        idx = np.pad(idx, (0, w * h - idx.size))
    idx = idx[:w * h].reshape(h, w)
    pal = open(pal_path, "rb").read()
    luma = D.pal_to_luma(pal)[idx].astype(np.uint8)
    box = D.crop_text_bbox(idx)
    if not box:
        return None
    crop = luma[box[1] : box[3], box[0] : box[2]]
    if crop.shape[0] < 2 or crop.shape[1] < 2:
        return None
    return TRANSFORM(Image.fromarray(crop, mode="L").convert("RGB"))


def main():
    ckpt, real_dir = sys.argv[1], sys.argv[2]
    gt_path = sys.argv[3] if len(sys.argv) > 3 else None
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = load_parseq(ckpt).to(device)

    events = []  # (pid, pts_s, text)
    for pj in sorted(Path(real_dir).glob("pid*/events.jsonl")):
        d = pj.parent
        pid = d.name
        for line in open(pj):
            ev = json.loads(line)
            ts, texts = [], []
            for rb in ev.get("rb", []):
                ip = d / f"evt{ev['evt']:03d}_r{rb['r']}.idx"
                pp = d / f"evt{ev['evt']:03d}_r{rb['r']}.pal"
                if not ip.exists():
                    continue
                t = crop_tensor(str(ip), str(pp), rb["w"], rb["h"])
                if t is None:
                    continue
                ts.append(t)
            if not ts:
                texts = []
            else:
                with torch.no_grad():
                    x = torch.stack(ts).to(device)  # (n,1,32,128)
                    logits = model(x)
                    preds, _ = model.tokenizer.decode(logits.softmax(-1))
                texts = list(preds)
            events.append((pid, ev["pts_s"], " ".join(texts)))

    # write predictions as a pseudo-vtt-like tsv
    print("pid\tpts_s\thyp")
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
    # group gt by pts
    gevents = []
    for pts, txt in gt:
        if gevents and abs(pts - gevents[-1][0]) < 0.02:
            gevents[-1][1].append(txt)
        else:
            gevents.append([pts, [txt]])
    # final-event selection on hyps: engine pending-buffer semantics
    # (continuation -> replace pending; divergence -> flush pending as final
    # at its packet pts; empty -> flush). Same rule as vf_dvbsub2text.c.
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
            pend = (pts, t)          # continuation: caption extends, pts = latest
        else:
            finals.append(pend)
            pend = (pts, t)
    if pend:
        finals.append(pend)
    # match by pts on the shared packet timeline (no offset: gt pts ARE
    # worksheet final pts = packet pts in this stream)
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
        # levenshtein (rows=ref, cols=hyp)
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
