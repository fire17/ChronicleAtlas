"""Streaming Hebrew recognition and timing coverage on public speech, held by fixture ID."""
import argparse
from collections import Counter
import concurrent.futures
import json
import os
from pathlib import Path
import resource
from tempfile import TemporaryDirectory
import time

import numpy as np
import sherpa_onnx as so

from voicepack import fetch
from speech.multilingual import examples, edits, tokens
from speech.smoke import report

def evaluate(clips, method, threads):
    recognizer = so.OnlineRecognizer.from_transducer(
        encoder="encoder.int8.onnx", decoder="decoder.int8.onnx", joiner="joiner.int8.onnx",
        tokens="tokens.txt", model_type="zipformer2", decoding_method=method, num_threads=threads)
    stats = Counter()
    latency, first = [], []
    start = time.monotonic()
    for reference, samples in clips:
        stream = recognizer.create_stream()
        prev = ""
        delay = None
        padded = np.pad(samples, (0,24000))
        for i in range(0, len(padded), 1600):
            stream.accept_waveform(16000, padded[i:i+1600])
            if i+1600>=len(padded):
                stream.input_finished()
            while recognizer.is_ready(stream):
                t = time.monotonic()
                recognizer.decode_stream(stream)
                hypothesis = recognizer.get_result(stream)
                latency.append((time.monotonic()-t)*1000)
                if hypothesis and delay is None:
                    delay = (i+1600)/16
                if not hypothesis.startswith(prev):
                    stats.update(revisions=1)
                prev = hypothesis
        text = recognizer.get_result(stream)
        if delay is not None:
            first.append(delay)
        ref, hyp = tokens(reference), tokens(text)
        pieces, times = recognizer.tokens(stream), recognizer.timestamps(stream)
        complete = "".join(pieces).replace("▁"," ").strip()==text.strip()
        stats.update(clips=1, seconds=len(samples)/16000, words=len(ref), edits=edits(ref,hyp),
            chars=sum(map(len,ref)), char_edits=edits("".join(ref),"".join(hyp)), decoded=int(bool(text)),
            pieces=len(pieces), attached=int(complete), word_breaks=sum(p.startswith(("▁"," ")) for p in pieces),
            timings=len(times), late=sum(t>=len(samples)/16000 for t in times),
            monotone=int(all(t>=0 and (j==0 or t>=times[j-1]) for j,t in enumerate(times))))
    assert stats["pieces"] and stats["clips"] and latency and first
    stats.update(wer=stats["edits"]/stats["words"], cer=stats["char_edits"]/stats["chars"],
        rtf=(time.monotonic()-start)/stats["seconds"], first_ms_p50=float(np.median(first)),
        chunk_ms_p95=float(np.percentile(latency,95)), max_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    return dict(stats)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--method",choices=["greedy_search","modified_beam_search"],required=True)
    args=p.parse_args()
    manifest=json.loads(Path("android/app/src/main/assets/hebrew.json").read_text())
    with TemporaryDirectory() as tmp:
        os.chdir(tmp)
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            list(pool.map(fetch,manifest))
        # Same 12 clips as the on-device alignment check, then an independent longer set.
        for label, offset, count, longer in [("matched",58,12,False),("long",0,32,True)]:
            clips=examples(Path(tmp),"he_il",offset,count,longer=longer)
            for threads in [1,2]:
                report(f"{label}-{args.method}-{threads}",evaluate(clips,args.method,threads))

if __name__=="__main__":
    main()
