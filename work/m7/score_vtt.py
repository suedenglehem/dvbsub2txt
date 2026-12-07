"""Score dvbsub2text WebVTT output against dvbsub ground-truth TSV.

Usage: score_vtt.py <file.vtt> <gt.tsv>
gt.tsv format: lang \t pid \t pts_sec \t text

Mirrors work/m7/eval_onnx.py scoring so filter output is comparable to the
Python champion numbers:
 - group cues by pts (±0.02) and join regions with " " (multi-region events),
 - fold progressive cues into finals (engine-finals rule k=max(4,len-3)),
 - search candidate offsets (gt[0] - cue[j]) instead of assuming cue[0]==gt[0],
 - CER + line-acc over matched events.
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


def group_by_pts(cues, thr=0.02):
    """Merge cues that share a pts (multi-region events) into one text."""
    out = []
    for pts, t in cues:
        if not t:
            continue
        if out and abs(pts - out[-1][0]) < thr:
            out[-1][1].append(t)
        else:
            out.append([pts, [t]])
    return [(p, " ".join(ts)) for p, ts in out]


def finals(hyps):
    """Engine-finals dedup (same rule as eval_onnx.py)."""
    out, pend = [], None
    for pts, t in hyps:
        if not t:
            if pend:
                out.append(pend)
                pend = None
            continue
        if pend is None:
            pend = (pts, t)
            continue
        k = max(4, len(pend[1]) - 3)
        if len(t) > len(pend[1]) and t[:k] == pend[1][:k]:
            pend = (pts, t)
        else:
            out.append(pend)
            pend = (pts, t)
    if pend:
        out.append(pend)
    return out


def score_at(offset, hyps, events):
    matched = la_num = err = tot = 0
    used = set()
    for pts, lines in events:
        target = pts - offset
        best, bi = None, -1
        for i, (hp, ht) in enumerate(hyps):
            if i in used:
                continue
            d = abs(hp - target)
            if best is None or d < best:
                best, bi = d, i
        if best is None or best > 1.0:
            continue
        used.add(bi)
        ref = " ".join(" ".join(lines).split())
        hyp = " ".join(hyps[bi][1].split())
        matched += 1
        err += lev(ref, hyp)
        tot += len(ref)
        la_den = 1
        la_num += (ref == hyp)
    return matched, la_num, err, tot


def main():
    vtt, gt_path = sys.argv[1], sys.argv[2]
    cues = parse_vtt(vtt)
    gt = []
    with open(gt_path, encoding="utf-8") as f:
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) >= 4:
                gt.append((float(p[2]), p[3].replace("\\N", " ")))
    gt.sort()
    if not cues or not gt:
        print("empty", len(cues), len(gt))
        return
    events = []
    for pts, txt in gt:
        if events and abs(pts - events[-1][0]) < 0.02:
            events[-1][1].append(txt)
        else:
            events.append([pts, [txt]])
    hyps = finals(group_by_pts(cues))
    best_key, best = None, None
    for j in range(min(len(hyps), len(events) + 5)):
        offset = events[0][0] - hyps[j][0]
        m, la, err, tot = score_at(offset, hyps, events)
        key = (m, la, -(err / max(tot, 1)))
        if best_key is None or key > best_key:
            best_key, best = key, (offset, m, la, err, tot)
    offset, m, la, err, tot = best
    print(f"events: gt={len(events)} hyp_finals={len(hyps)} matched={m} "
          f"CER={err/max(tot,1):.4f} line-acc={la}/{m} "
          f"({la/max(m,1):.3f}) offset={offset:.3f}")


main()
