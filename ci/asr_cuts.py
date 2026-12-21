"""Impact of hard storage boundaries, prior context and deferred utterance decoding."""
import os,json,tempfile,concurrent.futures,sys,time
from collections import Counter
from pathlib import Path
import numpy as np
import sherpa_onnx as so
from speech.smoke import report
from speech.multilingual import examples,tokens,edits
from voicepack import fetch
from phone_languages import engine
from alignment import extension

def read(model,x,hebrew):
    stream=model.create_stream()
    if hebrew:
        stream.accept_waveform(16000,np.pad(x,(0,24000)))
        stream.input_finished()
        while model.is_ready(stream): model.decode_stream(stream)
        text=model.get_result(stream)
        pieces=[p.replace("▁"," ") for p in model.tokens(stream)]
        times=[t-.24 for t in model.timestamps(stream)]
    else:
        stream.accept_waveform(16000,x)
        model.decode_stream(stream)
        result=stream.result
        text=result.text
        times=result.timestamps
        try: pieces=result.tokens
        except UnicodeError: return text,None
    if "".join(pieces).strip()!=text.strip() or len(times)!=len(pieces):
        return text,None
    words=[]
    for p,t in zip(pieces,times,strict=True):
        if not words or p.startswith(" "): words.append([p,t])
        else: words[-1][0]+=p
    return text,words

def test(model,data,locale):
    he=locale=="he_il"
    started=time.monotonic()
    results=Counter()
    for ref,x in data:
        reference=tokens(ref)
        # Cut once near the loudest 40ms block in the middle third, once
        # through the quietest such block. Neither condition uses transcript.
        power=np.mean(x[:len(x)//640*640].reshape(-1,640)**2,axis=1)
        lower=len(power)//3
        band=power[lower:2*lower]
        full=read(model,x,he)[0]
        results.update(seconds=len(x)/16000,clips=1,words=len(reference),whole=edits(reference,tokens(full)))
        for label,choice in [("loud",band.argmax()),("quiet",band.argmin())]:
            k=640*(lower+int(choice))+320
            left=read(model,x[:k],he)[0]
            right=read(model,x[k:],he)[0]
            pair=tokens(left)+tokens(right)
            base=edits(reference,pair)
            results[label+"_cut"]+=base
            results[label+"_activity"]+=int(power[k//640]>.03*power.max())
            for span in [800,2200]:
                a=max(0,k-span*16)
                _,w=read(model,x[a:],he)
                tag=f"{label}_{span}_"
                if w is None:
                    results[tag+"untimed"]+=1
                    delta=base
                else:
                    tail=tokens("".join(s for s,t in w if t>=(k-a)/16000))
                    delta=edits(reference,tokens(left)+tail)
                    results[tag+"changed"]+=int(tail!=tokens(right))
                results[tag+"edits"]+=delta
                results[tag+"better"]+=int(delta<base)
                results[tag+"worse"]+=int(delta>base)
    results.update(elapsed=time.monotonic()-started)
    report("hard-cuts-"+locale,dict(results))

def main():
    locale=sys.argv[1]
    he=locale=="he_il"
    manifest="hebrew" if he else "voicepack"
    rows=json.loads(Path(f"android/app/src/main/assets/{manifest}.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            list(pool.map(fetch,rows if he else rows[:3]))
        if he:
            model=so.OnlineRecognizer.from_transducer(encoder="encoder.int8.onnx",decoder="decoder.int8.onnx",
                tokens="tokens.txt",joiner="joiner.int8.onnx",model_type="zipformer2",num_threads=1)
        else:
            extension()
            model=engine(locale[:2],True)
        clips=examples(Path(tmp),locale,offset=4,count=24,longer=True)
        test(model,clips,locale)
if __name__=="__main__":main()
