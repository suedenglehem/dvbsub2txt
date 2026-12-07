"""Zero-shot CER for PP-OCRv4 rec on the real held-out tiles.

Mirrors work/m2/eval_crnn.py EXACTLY (same tile enumeration, tight-bbox
crop, engine pending-buffer final selection k=max(4,len-3), pts-match
offset 0, CER + line-acc). Only the recognizer differs: PP-OCRv4 rec
(paddle.inference) with ppocr CTCLabelDecode.

Usage: eval_paddle.py <infer_model_dir> <dict.txt> <real_dir> <gt.tsv>
  e.g. eval_paddle.py /dd2/andrei/dvbsub2/models/en_PP-OCRv4_rec_infer/en_PP-OCRv4_rec_infer \
       /dd2/andrei/dvbsub2/third_party/PaddleOCR/ppocr/utils/en_dict.txt \
       /dd2/andrei/dvbsub/samples/real/UK_E4 \
       /dd2/andrei/dvbsub/samples/real/gt_UK_E4_ho.tsv
"""
import json
import os
import sys
from pathlib import Path

import cv2
import numpy as np

REPO = "/dd2/andrei/dvbsub2/third_party/PaddleOCR"
sys.path.insert(0, REPO)

import paddle  # noqa: E402
from ppocr.postprocess.rec_postprocess import CTCLabelDecode  # noqa: E402

IMG_H, MAX_W, MIN_W = 48, 320, 16


def pal_to_luma(pal_bytes):
    p = np.frombuffer(pal_bytes[:4096], dtype="<u4").astype(np.uint32)
    r, g, b = (p & 0xFF).astype(np.float64), ((p >> 8) & 0xFF).astype(np.float64), \
              ((p >> 16) & 0xFF).astype(np.float64)
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    return np.pad(lum, (0, 256 - len(lum)))


def crop_text_bbox(idx2d, pad=4):
    m = idx2d != 0
    if not m.any():
        return None
    ys, xs = np.where(m)
    h, w = idx2d.shape
    x0, x1 = max(0, xs.min() - pad), min(w, xs.max() + 1 + pad)
    y0, y1 = max(0, ys.min() - pad), min(h, ys.max() + 1 + pad)
    return x0, y0, x1, y1


def tile_to_blob(idx_path, pal_path, w, h):
    idx = np.fromfile(idx_path, dtype=np.uint8)
    if idx.size < w * h:
        idx = np.pad(idx, (0, w * h - idx.size))
    idx = idx[:w * h].reshape(h, w)
    luma = pal_to_luma(open(pal_path, "rb").read())[idx].astype(np.uint8)
    box = crop_text_bbox(idx)
    if not box:
        return None
    crop = luma[box[1]:box[3], box[0]:box[2]]
    if crop.shape[0] < 2 or crop.shape[1] < 2:
        return None
    ch, cw = crop.shape
    w_out = int(round(cw * IMG_H / ch))
    w_out = min(MAX_W, max(MIN_W, w_out))
    img = cv2.resize(crop, (w_out, IMG_H), interpolation=cv2.INTER_LINEAR)
    img = np.stack([img] * 3, axis=-1).astype(np.float32)
    img = (img / 255.0 - 0.5) / 0.5
    return np.transpose(img, (2, 0, 1))  # (3,H,W)


def main():
    model_dir, dict_path, real_dir = sys.argv[1], sys.argv[2], sys.argv[3]
    gt_path = sys.argv[4] if len(sys.argv) > 4 else None

    cfg = paddle.inference.Config(
        os.path.join(model_dir, "inference.pdmodel"),
        os.path.join(model_dir, "inference.pdiparams"))
    try:
        cfg.enable_use_gpu(2000, 0)
    except Exception:
        cfg.enable_mkldnn()
    predictor = paddle.inference.create_predictor(cfg)
    iname = predictor.get_input_names()[0]
    oname = predictor.get_output_names()[0]
    decoder = CTCLabelDecode(character_dict_path=dict_path, use_space_char=True)

    events = []
    for pj in sorted(Path(real_dir).glob("pid*/events.jsonl")):
        d = pj.parent
        for line in open(pj):
            ev = json.loads(line)
            blobs = []
            for rb in ev.get("rb", []):
                ip = d / f"evt{ev['evt']:03d}_r{rb['r']}.idx"
                pp = d / f"evt{ev['evt']:03d}_r{rb['r']}.pal"
                if not ip.exists():
                    continue
                t = tile_to_blob(str(ip), str(pp), rb["w"], rb["h"])
                if t is not None:
                    blobs.append(t)
            if not blobs:
                events.append((d.name, ev["pts_s"], ""))
                continue
            wmax = max(b.shape[2] for b in blobs)
            x = np.zeros((len(blobs), 3, IMG_H, wmax), dtype=np.float32)
            for i, b in enumerate(blobs):
                x[i, :, :, :b.shape[2]] = b
            predictor.get_input_handle(iname).copy_from_cpu(x)
            predictor.run()
            logits = predictor.get_output_handle(oname).copy_to_cpu()
            texts = [t for t, _ in decoder(logits)]
            events.append((d.name, ev["pts_s"], " ".join(texts)))

    if gt_path:
        score(events, gt_path)
    else:
        for pid, pts, t in events:
            print(f"{pid}\t{pts:.3f}\t{t}")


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
