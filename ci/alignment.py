"""Extend only the exact Whisper base decoder and check its time alignment on a runner."""
from pathlib import Path
import base64
import hashlib
import json
import os
import tempfile
import time

import onnx
from onnx import helper as H, TensorProto as T
import numpy as np
import sherpa_onnx as so
from voicepack import fetch,synth

# OpenAI Whisper base alignment heads. Grouping is by zero-based layer.
HEADS={3:[1],4:[2,3,7],5:[1,2,4,6]}
BASE="9759d217388a01b3a4c7c15533201067b48ae819c4daafc8624e64b9409dc02d"


def encode(n):
    if n<128:
        return bytes([n])
    return bytes([128|(n%128)])+encode(n//128)


def extension():
    raw=Path("decoder.onnx").read_bytes()
    assert hashlib.sha256(raw).hexdigest()==BASE
    decoder=onnx.load_model_from_string(raw)
    graph=decoder.graph
    assert [(i.domain,i.version) for i in decoder.opset_import]==[("",13)]
    assert len(graph.output)==3
    assert len([n for n in graph.node if n.op_type=="Softmax"])==12
    # Only read weights *after* softmax. None of the model's previous operations change.
    patch=onnx.GraphProto()
    pieces=[]
    for layer,heads in HEADS.items():
        ids=f"heads_{layer}"
        source=f"/Softmax_{2*layer+1}_output_0"
        assert sum(source in node.output for node in graph.node)==1
        patch.initializer.append(H.make_tensor(ids,T.INT64,[len(heads)],heads))
        target=f"aligned_{layer}"
        patch.node.append(H.make_node("Gather",[source,ids],[target],axis=1))
        pieces.append(target)
    name="cross_attention_weights"
    patch.node.append(H.make_node("Concat",pieces,[name],axis=1))
    patch.output.append(H.make_tensor_value_info(name,T.FLOAT,["batch",8,"tokens","audio_frames"]))
    extra=patch.SerializeToString()
    size=graph.ByteSize()
    assert onnx.ModelProto.DESCRIPTOR.fields_by_name["graph"].number==7
    start=raw.index(b"\x3a"+encode(size))+1
    stop=start+len(encode(size))
    end=stop+size
    assert onnx.GraphProto.FromString(raw[stop:end])==graph
    length=encode(size+len(extra))
    updated=raw[:start]+length+raw[stop:end]+extra+raw[end:]
    check=onnx.load_model_from_string(updated)
    onnx.checker.check_model(check)
    print("Extension",start,stop,end,length.hex(),len(updated),hashlib.sha256(updated).hexdigest())
    print("Fields",base64.b64encode(extra).decode())
    Path("aligned.onnx").write_bytes(updated)


def decode(pcm,aligned):
    model=so.OfflineRecognizer.from_whisper(encoder="encoder.onnx",
          decoder="aligned.onnx" if aligned else "decoder.onnx",tokens="tokens.txt",language="",
          task="transcribe",num_threads=2,enable_token_timestamps=aligned)
    stream=model.create_stream()
    stream.accept_waveform(16000,pcm)
    t=time.monotonic()
    model.decode_stream(stream)
    r=stream.result
    print("Decode",aligned,round(time.monotonic()-t,4),r.text,flush=True)
    print("Join",repr(r.text),repr("".join(r.tokens)))
    if aligned:
        print("Aligned",list(zip(r.tokens,r.timestamps,r.durations)),flush=True)
        assert len(r.tokens)==len(r.timestamps)==len(r.durations)>0
        assert all(np.diff(r.timestamps)>=0)
        assert all(0<=a<len(pcm)/16_000+.1 for a in r.timestamps)
    return r.text


def main():
    manifest=json.loads(Path("android/app/src/main/assets/voicepack.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        for row in manifest[:3]:
            fetch(row)
        extension()
        first=synth("en-us+m3","We should meet in the park on Saturday morning.")
        last=synth("en-gb+f3","I will bring some water for everyone.")
        print("Boundaries",len(first)/16000,1+len(first)/16000)
        pcm=np.concatenate([first,np.zeros(16000,np.float32),last])
        assert decode(pcm,False)==decode(pcm,True)


if __name__=="__main__":
    main()
