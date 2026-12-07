"""Export PARSeq checkpoint to ONNX for the dvbsub2text OCR seam.

Usage: export_parseq_onnx.py <parseq.ckpt> <out.onnx>
Writes opset-17 dynamic-batch ONNX + a meta json the filter reads
({vocab, img_h} for CRNN; parseq uses {arch:"parseq", img_w:128, img_h:32}).

Input: (B,1,32,128) float in [-1,1] (same normalization as training).
Output: (B, T, C) logits, C = len(vocab)+1 (CTC, blank = last).
"""
import json
import sys

import torch

sys.path.insert(0, "/dd2/andrei/dvbsub2/third_party/parseq")
from strhub.models.utils import create_model  # noqa: E402

CHARSET = ("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
           "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~£–")
IMG = (32, 128)
MAXLEN = 48


def main():
    ckpt_path, out_path = sys.argv[1], sys.argv[2]
    ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    sd = ckpt["state_dict"] if "state_dict" in ckpt else ckpt
    # keys are already system-relative ("model.*"); do not strip
    # NAR inference mode: decode_ar=False + refine_iters=0 -> no AR loop,
    # no Where nodes (ORT v32 CPU has no Where(16) int64 kernel).
    model = create_model(
        "parseq",
        pretrained=False,
        charset_train=CHARSET,
        charset_test=CHARSET,
        max_label_length=MAXLEN,
        img_size=list(IMG),
        resolve_conf=True,
        decode_ar=False,
        refine_iters=0,
    )
    model.load_state_dict(sd, strict=False)
    model.eval()

    # system forward: (B,1,32,128) -> (B,T,C) logits
    class DecodeWrap(torch.nn.Module):
        def __init__(self, m):
            super().__init__()
            self.m = m

        def forward(self, x):
            return self.m(x)

    wrap = DecodeWrap(model)
    x = torch.randn(2, 3, IMG[0], IMG[1])
    with torch.no_grad():
        logits = wrap(x)
    print("logits shape:", tuple(logits.shape))
    torch.onnx.export(
        wrap, x, out_path,
        input_names=["image"], output_names=["logits"],
        dynamic_axes={"image": {0: "batch"}, "logits": {0: "batch"}},
        opset_version=17,
        dynamo=False,   # legacy exporter: onnxscript/ml_dtypes clash w/ numpy 1.26
    )
    # head predicts tokens skipping <bos>,<pad>: logits idx 0 = <eos>, 1..96 = charset
    toks = ["[E]"] + list(CHARSET)
    with open(out_path + ".meta.json", "w") as f:
        json.dump({"arch": "parseq", "vocab_chars": CHARSET,
                   "img_h": IMG[0], "img_w": IMG[1], "max_len": MAXLEN,
                   "channels": 3, "head_tokens": toks}, f, ensure_ascii=False)
    print("wrote", out_path)


main()
