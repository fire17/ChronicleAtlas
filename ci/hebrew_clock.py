"""Bound first and last Hebrew transducer emissions with public utterance activity markers."""
import concurrent.futures
import json, os, tempfile
from pathlib import Path

import numpy as np
import sherpa_onnx as so
from voicepack import fetch
from speech.multilingual import examples,tokens,edits
from speech.smoke import report

def marked(x):
    rms=np.sqrt(np.mean(x[:len(x)//160*160].reshape(-1,160)**2,axis=1))
    active=np.flatnonzero(rms>=max(.02*rms.max(),2*np.percentile(rms,10)))
    if not len(active): return None
    return int(active[0]*10), int(active[-1]*10+10)

def test(asr,clips,part):
    samples=[]
    for ref,x in clips:
        activity=marked(x)
        if activity is None: continue
        a,b=activity
        s=asr.create_stream()
        s.accept_waveform(16000,np.pad(x,(16000,32000)))
        s.input_finished()
        while asr.is_ready(s): asr.decode_stream(s)
        raw=asr.get_result(s)
        stamps=asr.timestamps(s)
        times=np.array(stamps)*1000-1000
        if len(times)<2: continue
        pieces=[v.replace("▁"," ") for v in asr.tokens(s)]
        heads=[i for i,p in enumerate(pieces) if i==0 or p.startswith(' ')]
        if not heads: continue
        samples.append([times[0]-a,times[-1]-b,times[heads[-1]]-b,np.median(np.diff(times)),
                        edits(tokens(ref),tokens(raw)),len(tokens(ref)),len(pieces),len(times),int("".join(pieces).strip()==raw.strip())])
    rows=np.array(samples)
    report("marks-"+part,dict(examples=len(samples),stats=["start","end","last_word","token_step"],
        p10_p25_p50_p75_p90=np.percentile(rows[:,:4],[10,25,50,75,90],axis=0).round().astype(int).T.tolist(),
        edits_words_pieces_timestamps_join=rows[:,4:].sum(axis=0).astype(int).tolist()))
    assert len(rows)>=10

def main():
    manifest=json.loads(Path("android/app/src/main/assets/hebrew.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            list(pool.map(fetch,manifest))
        asr=so.OnlineRecognizer.from_transducer(encoder="encoder.int8.onnx", decoder="decoder.int8.onnx",
            joiner="joiner.int8.onnx", tokens="tokens.txt", model_type="zipformer2", num_threads=1)
        test(asr,examples(Path(tmp),"he_il",0,56),"short")
        test(asr,examples(Path(tmp),"he_il",0,36,longer=True),"long")

if __name__=="__main__":
    main()
