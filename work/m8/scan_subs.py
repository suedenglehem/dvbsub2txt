"""Scan tsduck TS corpus for DVB subtitle streams.

Per file: ffprobe -show_streams (JSON); report subtitle streams
(codec_name=dvb_subtitle etc), their PID, language tag, and duration.
Writes work/m8/scan_subs.tsv sorted by number of subtitle streams.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path("/dd2/andrei/claude/tsduck/files/streams")
FFPROBE = "/home/andrei/bin/ffprobe"
OUT = Path("/dd2/andrei/dvbsub2/work/m8/scan_subs.tsv")


def probe(fp: Path):
    try:
        r = subprocess.run(
            [FFPROBE, "-v", "quiet", "-print_format", "json",
             "-show_format", "-show_streams", str(fp)],
            capture_output=True, text=True, timeout=120)
        return json.loads(r.stdout)
    except Exception as e:
        return {"_err": str(e)}


def main():
    rows = []
    files = sorted(ROOT.rglob("*.ts"))
    for i, fp in enumerate(files, 1):
        d = probe(fp)
        rel = str(fp.relative_to(ROOT))
        if "_err" in d:
            rows.append((rel, 0, "-", f"ERR {d['_err']}"))
            print(f"[{i}/{len(files)}] {rel} ERR", flush=True)
            continue
        subs = [s for s in d.get("streams", []) if s.get("codec_type") == "subtitle"]
        langs = ",".join(s.get("tags", {}).get("language", "-") for s in subs)
        pids = ",".join(str(s.get("pid", "?")) for s in subs)
        dur = d.get("format", {}).get("duration", "?")
        rows.append((rel, len(subs), f"{langs}|{pids}", dur))
        print(f"[{i}/{len(files)}] {rel} subs={len(subs)} [{langs}] pid={pids} dur={dur}", flush=True)
    rows.sort(key=lambda r: -r[1])
    with open(OUT, "w") as f:
        for rel, n, langs, dur in rows:
            f.write(f"{rel}\t{n}\t{langs}\t{dur}\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
