"""Build PARSeq LMDB datasets from the dvbsub manifest format.

Manifest line (tab-separated):
    lang  idx_path  pal_path  w  h  x  y  pts  dur  text
The .idx file is w*h palette indices; .pal is a 768-byte RGB palette.
Renders the full frame, crops the tight text bbox (same rule as the training
pipeline / the dvbsub2text filter), saves as grayscale PNG.

LMDB layout (parseq strhub/data/dataset.py):
    num-samples        -> int
    image-%09d         -> PNG bytes
    label-%09d         -> text

Usage: make_lmdb.py <out.lmdb> <manifest.tsv> [--oversample N] [--limit N]
"""
import io
import sys

import lmdb
import numpy as np
from PIL import Image

sys.path.insert(0, "/dd2/andrei/dvbsub/python/models")
import data as D  # noqa: E402  (sibling project data pipeline: pal_to_luma, crop_text_bbox)


def crop_png(idx_path, pal_path, w, h):
    idx = np.fromfile(idx_path, dtype=np.uint8)
    if idx.size < w * h:
        idx = np.pad(idx, (0, w * h - idx.size))
    idx = idx[: w * h].reshape(h, w)
    pal = open(pal_path, "rb").read()
    luma = D.pal_to_luma(pal)[idx].astype(np.uint8)
    box = D.crop_text_bbox(idx)
    if not box:
        return None
    crop = luma[box[1] : box[3], box[0] : box[2]]
    if crop.shape[0] < 2 or crop.shape[1] < 2:
        return None
    buf = io.BytesIO()
    Image.fromarray(crop, mode="L").save(buf, format="PNG")
    return buf.getvalue()


def main():
    out = sys.argv[1]
    oversample = 1
    limit = 0
    manifests = []
    for i, a in enumerate(sys.argv):
        if a == "--oversample":
            oversample = int(sys.argv[i + 1])
        elif a == "--limit":
            limit = int(sys.argv[i + 1])
        elif not a.startswith("-") and i >= 2:
            manifests.append(a)

    env = lmdb.open(out, map_size=2**34)
    n = 0
    with env.begin(write=True) as txn:
        for manifest in manifests:
            with open(manifest, encoding="utf-8") as f:
                for line in f:
                    p = line.rstrip("\n").split("\t")
                    if len(p) < 10:
                        continue
                    idx_path, pal_path, w, h, text = p[1], p[2], int(p[3]), int(p[4]), p[9]
                    if not idx_path.startswith("/"):
                        idx_path = "/dd2/andrei/dvbsub/" + idx_path
                    if not pal_path.startswith("/"):
                        pal_path = "/dd2/andrei/dvbsub/" + pal_path
                    text = text.replace("\\N", " ")  # multi-line captions: single-line join
                    if limit and n >= limit:
                        break
                    png = crop_png(idx_path, pal_path, w, h)
                    if png is None:
                        continue
                    for _ in range(oversample):
                        n += 1
                        txn.put(f"image-{n:09d}".encode(), png)
                        txn.put(f"label-{n:09d}".encode(), text.encode())
                        if limit and n >= limit:
                            break
        txn.put("num-samples".encode(), str(n).encode())
    env.close()
    print(f"{out}: {n} samples")


main()
