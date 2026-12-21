"""Probe a reversible decoder-only attention output extension on the runner."""
from pathlib import Path
from collections import Counter
import hashlib
import json
import os
import tempfile
import onnx
from onnx import helper as H, TensorProto as T
import numpy as np
import sherpa_onnx as so
from voicepack import fetch,synth

HEADS={3:[1],4:[2,3,7],5:[1,2,4,6]}
BASE="9759d217388a01b3a4c7c15533201067b48ae819c4daafc8624e64b9409dc02d"


def inspect():
    raw=Path("decoder.onnx").read_bytes()
    assert hashlib.sha256(raw).hexdigest()==BASE
    decoder=onnx.load_model_from_string(raw)
    graph=decoder.graph
    print("ABI",[(item.domain,item.version) for item in decoder.opset_import])
    print("Ops",Counter(n.op_type for n in graph.node))
    print("Output",[(item.name,item.type.tensor_type.elem_type) for item in graph.output])
    for n in graph.node:
        if n.op_type in ("Softmax","Attention","MultiHeadAttention"):
            print("Attention",n.name,list(n.input),list(n.output))
    return decoder


def main():
    manifest=json.loads(Path("android/app/src/main/assets/voicepack.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        for row in manifest[:3]:
            fetch(row)
        inspect()


if __name__=="__main__":
    main()
