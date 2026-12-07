"""Export dvbsub English CRNN to ONNX in FLOAT16 (opset 17, dynamic W).

Mirrors export_crnn_onnx.py; weights + input are half. CUDA EP consumes
the FLOAT16 input tensor (filter fp16=1).
"""
import sys, json
import torch

sys.path.insert(0, "/dd2/andrei/dvbsub/python")
from models.crnn import CRNN

CK = sys.argv[1] if len(sys.argv) > 1 else "/dd2/andrei/dvbsub/runs/crnn_stage2en.pt"
OUT = sys.argv[2] if len(sys.argv) > 2 else "/dd2/andrei/dvbsub2/work/m1/crnn_stage2en_fp16.onnx"

ck = torch.load(CK, map_location="cpu", weights_only=False)
vocab, img_h = ck["vocab"], ck["img_h"]
model = CRNN(vocab, img_h=img_h)
model.load_state_dict(ck["model"])
model.eval()
model.half()

class _MeanH(torch.nn.Module):
    def forward(self, x):
        return x.mean(dim=2, keepdim=True)

for i, m in enumerate(model.cnn):
    if isinstance(m, torch.nn.AdaptiveAvgPool2d):
        model.cnn[i] = _MeanH()

dummy = torch.zeros(1, 1, img_h, 64, dtype=torch.float16)
torch.onnx.export(
    model, dummy, OUT,
    input_names=["input"], output_names=["logits"],
    dynamic_axes={"input": {2: "height", 3: "width"}, "logits": {1: "frames"}},
    opset_version=17, dynamo=False,
)

import onnx
g = onnx.load(OUT)
onnx.checker.check_model(g)
with open(OUT + ".meta.json", "w") as f:
    json.dump({"vocab": vocab, "img_h": img_h}, f)
print("exported fp16", OUT, "vocab_len", len(vocab), "img_h", img_h)
