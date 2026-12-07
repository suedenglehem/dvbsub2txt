"""Build fine-tune dict: PP-OCRv4 en_dict (95) + the two vocab extras (£, –).

Keeps en_dict line order (same class ids as the released en model for the
overlapping 95 chars); appends £– at the end. use_space_char=True in the
config appends the space class like en training did.
"""
en = open("/dd2/andrei/dvbsub2/third_party/PaddleOCR/ppocr/utils/en_dict.txt",
          encoding="utf-8").read().splitlines()
vo = open("/dd2/andrei/dvbsub2/work/m1/vocab.txt", encoding="utf-8").read()
extra = [c for c in sorted(set(vo) - set(en) - {" "})]
out = en + extra
assert len(out) == len(set(out)), "duplicate chars"
with open("/dd2/andrei/dvbsub2/work/m7/dict_97.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(out) + "\n")
print("dict_97.txt:", len(out), "chars; extras:", extra)
