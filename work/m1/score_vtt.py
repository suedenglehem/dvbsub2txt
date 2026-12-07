"""Score dvbsub2text WebVTT output against dvbsub ground-truth TSV.

Usage: score_vtt.py <file.vtt> <gt.tsv>
gt.tsv format: lang \t pid \t pts_sec \t text
Matches cues to gt lines by pts (auto offset from first pair), reports CER and
line accuracy over matched events.
"""
import re, sys


def parse_vtt(path):
    cues = []
    with open(path, encoding="utf-8") as f:
        blocks = f.read().split("\n\n")
    for b in blocks:
        m = re.search(r"((?:\d+:)?\d+:[\d.]+)\s*-->", b)
        if not m:
            continue
        fields = m[1].split(":")
        if len(fields) == 3:
            start = int(fields[0]) * 3600 + int(fields[1]) * 60 + float(fields[2])
        else:
            start = int(fields[0]) * 60 + float(fields[1])
        text = "\n".join(l for l in b.splitlines() if "-->" not in l and l.strip() and not l.startswith("WEBVTT"))
        cues.append((start, text.strip()))
    return cues


def lev(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def main():
    vtt, gt_path = sys.argv[1], sys.argv[2]
    cues = parse_vtt(vtt)
    gt = []
    with open(gt_path, encoding="utf-8") as f:
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) >= 4:
                gt.append((float(p[2]), p[3]))
    gt.sort()
    if not cues or not gt:
        print("empty", len(cues), len(gt))
        return
    offset = gt[0][0] - cues[0][0]
    # group gt by pts (events)
    events = []
    for pts, txt in gt:
        if events and abs(pts - events[-1][0]) < 0.02:
            events[-1][1].append(txt)
        else:
            events.append([pts, [txt]])
    matched = 0
    err = tot = 0
    la_num = la_den = 0
    used = set()
    for pts, lines in events:
        target = pts - offset
        best, bi = None, -1
        for i, (cs, ct) in enumerate(cues):
            if i in used:
                continue
            d = abs(cs - target)
            if best is None or d < best:
                best, bi = d, i
        if best is None or best > 1.0:
            continue
        used.add(bi)
        ref = "\n".join(lines)
        hyp = cues[bi][1]
        matched += 1
        e = lev(ref, hyp)
        err += e
        tot += len(ref)
        la_den += 1
        la_num += (ref == hyp)
    print(f"events: gt={len(events)} cues={len(cues)} matched={matched} "
          f"CER={err/max(tot,1):.4f} line-acc={la_num}/{la_den} "
          f"({la_num/max(la_den,1):.3f})")


main()
