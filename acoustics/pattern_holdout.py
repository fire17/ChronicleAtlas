"""Fixed 100 ms lookahead and 0.60 threshold on additional single-mic meetings."""
import argparse
from pathlib import Path
import tempfile
import time
import urllib.error
import numpy as np

from .pattern_trial import training,train,infer,score,clips,report
from speech.models import fetch
from speech.mobile_stride import URL,DIGEST
from speech.pulse import Segmenter,Stream,Policy


def pulse(model,pcm,n):
    t=time.perf_counter()
    worker=Stream(model,Policy(2000,2000))
    coarse=np.concatenate([worker.push(pcm[i:i+32000]) for i in range(0,len(pcm),32000)])
    # 10-ms posterior ticks have their centers at 5 + 10*k milliseconds.
    p=np.interp(32+20*np.arange(n),5+10*np.arange(len(coarse)),coarse)
    return p,time.perf_counter()-t


def model_file(root):
    for i in range(3):
        try:
            return fetch(root/"segments.onnx",URL,5992913,DIGEST,True)
        except urllib.error.HTTPError as e:
            if i==2 or e.code not in (429,502,503,504):raise
            delay=e.headers.get('Retry-After','')
            time.sleep(max(60, int(delay) if delay.isdigit() and len(delay)<4 else 90))


def trial(net,root,shard,model):
    collect=[]
    seconds=0
    for pcm,ref in clips(root,True,count=3,start_s=60,end_s=240,shard=shard):
        p,y,t=infer(net,pcm,ref,5,"relative")
        q,u=pulse(model,pcm,len(p))
        seconds+=len(pcm)/16_000
        collect.append((p,y,q,t,u))
    p,y,q=[np.concatenate([r[i] for r in collect]) for i in range(3)]
    a,b=[sum(r[i] for r in collect) for i in (3,4)]
    report("seconds",dict(shard=shard,seconds=seconds,small=a,primary=b,
                          small_rtf=a/seconds,primary_rtf=b/seconds))
    for tag,probs,threshold in [
            ("relative",p,.60),("primary",q,.50),
            ("union",np.maximum(p/.60,q/.50),1.),
            ("both",np.minimum(p/.60,q/.50),1.),
            ("mix",.7*q+.3*p,.53)]:
        report(tag,dict(shard=shard,**score(y,probs,threshold)))


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("--allow-download",action="store_true",required=True)
    cli.parse_args()
    with tempfile.TemporaryDirectory() as path:
        root=Path(path)
        print("AMI SDM CC BY 4.0 / training shards 0-3, validation shards 1-2. No corpus artifacts retained.")
        model=Segmenter(model_file(root),threads=1)
        net=train(list(training(root,4)),view="relative",lag=5)
        for shard in [4,5]:
            trial(net,root,shard,model)


if __name__=="__main__":main()
