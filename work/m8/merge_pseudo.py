"""Merge confidence-gated pseudo-labels into the M7 PaddleOCR corpus.

Reads work/m8/pseudo/*.tsv rows (relpath pts text conf), gates by
conf >= threshold, crops each tile exactly like pseudo_label.py
(tight-bbox pad 4 luma crop), saves grayscale PNGs under
work/m7/data/train/img_tsduck/, and writes rec_gt_tsduck.txt with
each kept tile duplicated --dup times (matches the LMDB recipe's ×8
real-tile augmentation).

Quality gates:
  - conf >= --conf (default 0.95)
  - text length <= 50 (corpus max)
  - dedup by (md5(png bytes), text) — parallel subtitle streams repeat
    the same event

Usage: merge_pseudo.py [--conf 0.95] [--dup 8]
  -> work/m7/data/train/img_tsduck/*.png
  -> work/m7/data/train/rec_gt_tsduck.txt
"""
import argparse
import hashlib
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, "/dd2/andrei/dvbsub/python/models")

import data as D  # noqa: E402

PSEUDO_DIR = Path("/dd2/andrei/dvbsub2/work/m8/pseudo")
REAL_ROOT = Path("/dd2/andrei/dvbsub2/work/m8/real")
TRAIN_DIR = Path("/dd2/andrei/dvbsub2/work/m7/data/train")
IMG_DIR = TRAIN_DIR / "img_tsduck"
OUT_GT = TRAIN_DIR / "rec_gt_tsduck.txt"
IMG_H = 48
MAX_LEN = 50


def crop_png(idx_path, pal_path, w, h):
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
    return crop


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--conf", type=float, default=0.95)
    ap.add_argument("--dup", type=int, default=8)
    a = ap.parse_args()
    IMG_DIR.mkdir(parents=True, exist_ok=True)

    seen = set()
    kept = 0
    stats = {"rows": 0, "low_conf": 0, "too_long": 0, "no_crop": 0,
             "dup_img": 0}
    with open(OUT_GT, "w", encoding="utf-8") as f:
        for tsv in sorted(PSEUDO_DIR.glob("*.tsv")):
            src = tsv.stem
            for line in open(tsv):
                rel, pts, text, conf = line.rstrip("\n").split("\t")
                conf = float(conf)
                stats["rows"] += 1
                if conf < a.conf:
                    stats["low_conf"] += 1
                    continue
                if len(text) > MAX_LEN:
                    stats["too_long"] += 1
                    continue
                pid, evt = rel.split("/")
                ev, r = evt.split("_r")
                idx_p = REAL_ROOT / src / pid / f"{ev}.idx"
                pal_p = REAL_ROOT / src / pid / f"{ev}.pal"
                ev_n = int(ev[3:])
                crop = crop_from_event(src, pid, ev_n, int(r))
                if crop is None:
                    stats["no_crop"] += 1
                    continue
                ok, buf = cv2.imencode(".png", crop)
                key = (hashlib.md5(buf.tobytes()).hexdigest(), text)
                if key in seen:
                    stats["dup_img"] += 1
                    continue
                seen.add(key)
                name = f"{src}__{pid}__evt{ev_n:03d}_r{r}.png"
                cv2.imwrite(str(IMG_DIR / name), crop)
                for _ in range(a.dup):
                    f.write(f"img_tsduck/{name}\t{text}\n")
                kept += 1
    print("stats:", stats)
    print(f"kept {kept} tiles x{a.dup} = {kept * a.dup} lines -> {OUT_GT}")


def crop_from_event(src, pid, ev_n, r):
    import json
    pj = REAL_ROOT / src / pid / "events.jsonl"
    for line in open(pj):
        ev = json.loads(line)
        if ev["evt"] != ev_n:
            continue
        for rb in ev.get("rb", []):
            if rb["r"] != r:
                continue
            return crop_png(str(pj.parent / f"evt{ev_n:03d}_r{r}.idx"),
                            str(pj.parent / f"evt{ev_n:03d}_r{r}.pal"),
                            rb["w"], rb["h"])
    return None


main()
