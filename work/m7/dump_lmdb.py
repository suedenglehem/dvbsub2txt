"""Dump PaddleOCR rec train/val lists from the M2 tile LMDBs.

PaddleOCR SimpleDataSet format: rec_gt.txt lines "relpath<TAB>label",
images under dataset_root. LMDB keys: num-samples, image-%09d (PNG bytes),
label-%09d (utf-8). Same tiles the CRNN/PARSeq recipes used.

Usage: dump_lmdb.py <lmdb_dir> <out_dir>
"""
import lmdb
import os
import sys


def dump(src, out):
    os.makedirs(os.path.join(out, "img"), exist_ok=True)
    env = lmdb.open(src, readonly=True, max_readers=64, subdir=True)
    with env.begin() as txn:
        n = int(txn.get(b"num-samples"))
        with open(os.path.join(out, "rec_gt.txt"), "w", encoding="utf-8") as f:
            for i in range(1, n + 1):
                img = txn.get(f"image-{i:09d}".encode())
                lab = txn.get(f"label-{i:09d}".encode()).decode()
                name = f"{i:06d}.png"
                with open(os.path.join(out, "img", name), "wb") as w:
                    w.write(img)
                f.write(f"img/{name}\t{lab}\n")
    env.close()
    print(f"{src} -> {out}: {n} samples")


if __name__ == "__main__":
    dump(sys.argv[1], sys.argv[2])
