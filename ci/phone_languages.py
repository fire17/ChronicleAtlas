"""Public FLEURS transcription-only check of the decoder and its optional timing path."""
from pathlib import Path
from collections import Counter
import argparse
import os
import time
import tempfile
import json

import numpy as np
import sherpa_onnx as so
from alignment import extension
from voicepack import fetch
from speech.multilingual import examples,edits,tokens,FILES
from speech.smoke import report


def engine(lang,enable):
    return so.OfflineRecognizer.from_whisper(encoder="encoder.onnx",
        decoder="aligned.onnx",tokens="tokens.txt",language=lang,task="transcribe",
        num_threads=2,enable_token_timestamps=enable)


def evaluate(model,clips):
    score=Counter()
    turns=[]
    t=time.monotonic()
    for reference,x in clips:
        stream=model.create_stream()
        stream.accept_waveform(16_000,x)
        model.decode_stream(stream)
        r=stream.result
        words=tokens(reference)
        output=tokens(r.text)
        turns.append(r.text)
        score.update(n=1,seconds=len(x)/16_000,reference=len(words),edits=edits(words,output),
                     chars=sum(map(len,words)),char_edits=edits("".join(words),"".join(output)))
        try:
            chunks=r.tokens
        except UnicodeError:
            score.update(token_decode_error=1)
            continue
        if (len(chunks)!=len(r.timestamps) or len(chunks)!=len(r.durations) or not chunks):
            score.update(no_tokens=1)
            continue
        score.update(tokens=len(chunks))
        if "".join(chunks).strip()!=r.text.strip() or any(not p or "\ufffd" in p for p in chunks):
            score.update(unmatched_text=1)
            continue
        grouped=[]
        for part,start,length in zip(chunks,r.timestamps,r.durations,strict=True):
            a,b=round(1000*start),round(1000*(start+length))
            if not grouped or part[0].isspace():
                grouped.append([a,b])
            else:
                grouped[-1][1]=max(grouped[-1][1],b)
        fragile=sum(a>=b or a<0 or b>len(x)//16 or (i>0 and a<grouped[i-1][1])
                    for i,(a,b) in enumerate(grouped))
        score.update(groups=len(grouped),invalid=fragile,all_timed=int(not fragile))
    score.update(wer=score['edits']/score['reference'],cer=score['char_edits']/score['chars'],
                 rtf=(time.monotonic()-t)/score["seconds"])
    return dict(score),turns


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--locale",choices=list(FILES),required=True)
    locale=p.parse_args().locale
    manifest=json.loads(Path("android/app/src/main/assets/voicepack.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        for row in manifest[:3]:
            fetch(row)
        extension()
        clips=examples(Path(tmp),locale,offset=58 if locale=="he_il" else 18,count=12)
        auto,base=evaluate(engine("",True),clips)
        fixed,forced=evaluate(engine(locale[:2],True),clips)
        report("auto-"+locale,auto)
        report("fixed-"+locale,fixed)
        report("language-change-"+locale,{"texts":sum(a!=b for a,b in zip(base,forced,strict=True))})


if __name__=="__main__":
    main()
