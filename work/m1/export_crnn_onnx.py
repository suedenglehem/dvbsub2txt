"""Export dvbsub English CRNN to ONNX (opset 17, dynamic W).

Input:  [1, 1, 48, W]  float32, normalized (x-0.5)/0.5, W = w_out+4 (multiple of 4 + 4)
Output: [1, T, C]      logits, T = W/4, C = len(vocab)+1 (blank = last)
"""
import sys, json
import torch

sys.path.insert(0, "/dd2/andrei/dvbsub/python")
from models.crnn import CRNN

CK = sys.argv[1] if len(sys.argv) > 1 else "/dd2/andrei/dvbsub/runs/crnn_stage2en.pt"
OUT = sys.argv[2] if len(sys.argv) > 2 else "/dd2/andrei/dvbsub2/work/m1/crnn_stage2en.onnx"

ck = torch.load(CK, map_location="cpu", weights_only=False)
vocab, img_h = ck["vocab"], ck["img_h"]
model = CRNN(vocab, img_h=img_h)
model.load_state_dict(ck["model"])
model.eval()

# AdaptiveAvgPool2d((1, None)) is not ONNX-exportable with dynamic W;
# pooling H to exactly 1 == mean over H. Swap for export (numerically identical).
class _MeanH(torch.nn.Module):
    def forward(self, x):
        return x.mean(dim=2, keepdim=True)

for i, m in enumerate(model.cnn):
    if isinstance(m, torch.nn.AdaptiveAvgPool2d):
        model.cnn[i] = _MeanH()

dummy = torch.zeros(1, 1, img_h, 64)
torch.onnx.export(
    model, dummy, OUT,
    input_names=["input"], output_names=["logits"],
    dynamic_axes={"input": {2: "height", 3: "width"}, "logits": {1: "frames"}},
    opset_version=17, dynamo=False,
)

# graph sanity: T = W/4 via AdaptiveAvgPool + GRU; check exported with onnx
import onnx
g = onnx.load(OUT)
onnx.checker.check_model(g)
print("exported", OUT, "vocab_len", len(vocab), "img_h", img_h)
with open(OUT + ".meta.json", "w") as f:
    json.dump({"vocab": vocab, "img_h": img_h}, f)
print("meta written", OUT + ".meta.json")
