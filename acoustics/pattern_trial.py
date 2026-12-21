"""Train a tiny causal risk detector in memory. Save no examples, voices or weights."""
from __future__ import annotations
from pathlib import Path
import argparse
import tempfile
import time
import numpy as np

from speech.meetings import SOURCE,excerpt,clips,simultaneous
from speech.models import fetch
from speech.smoke import report
from .patterns import init,gradient,features,forward,Stream,N,HOP,CONTEXT
from .voicing_trial import mask

SETS=[
    ("train-00000-of-00019.parquet",550211795,"8aa55acc78ac07a0590d860608269ea31475100e08c8f60f02be4c90f3cf5cee"),
    ("train-00001-of-00019.parquet",513840318,"8e2aca8dff0676869a575efbdcc26b8b672d8d156263502a767436a2aa67a603"),
    ("train-00002-of-00019.parquet",338246081,"502b72eeafb185e15c8df4b157e3d1db0c40a29307b835e0cb048559c8b1243b"),
    ("train-00003-of-00019.parquet",478403354,"7dafe4aabd44d8d2075a71ddcbee5d8a145d4f349c6209460c31ef97aa2448db"),
]


def training(root,nsets,*,extra_factory=None):
    import pyarrow.parquet as pq
    for part,size,oid in SETS[:nsets]:
        path=fetch(root/part,SOURCE+"/"+part,size,oid,True)
        reader=pq.ParquetFile(path)
        for batch in reader.iter_batches(batch_size=1,use_threads=False):
            rec=batch.to_pylist()[0]
            end=min(660,int(max(rec["timestamps_end"]))-2)
            start=30
            if end-start<45:continue
            t0=time.perf_counter()
            pcm=excerpt(rec["audio"]["bytes"],start,end)
            records=[(round((s-start)*1000),round((e-start)*1000),i)
                     for s,e,i in zip(rec["timestamps_start"],rec["timestamps_end"],rec["speakers"],strict=True)
                     if e>start and s<end]
            records=[(max(a,0),min((end-start)*1000,b),i) for a,b,i in records if max(a,0)<min((end-start)*1000,b)]
            del rec
            data=features(pcm,extra_factory() if extra_factory else None)
            y=labels(records,len(data))
            report("train",dict(frames=len(y),overlap=int((y==2).sum()),elapsed=time.perf_counter()-t0))
            yield data,y
        reader.close()
        path.unlink()


def labels(ref,n):
    t=(np.arange(n)*HOP+N//2)/16
    return mask(t,ref).astype(np.int8)+mask(t,simultaneous(ref)).astype(np.int8)


def train(train_set,*,seed=251,lag=5,steps=1000,view="all"):
    """Uniform excerpts, never crossing sessions. Lag in 20 ms frames."""
    rng=np.random.default_rng(seed)
    length=96
    batch=24
    if view=="relative":
        from .pattern_scale import normalized
        train_set=[(normalized(x),y) for x,y in train_set]
    norm=np.concatenate([seq for seq,_ in train_set])
    mean=norm.mean(axis=0,dtype=np.float64).astype(np.float32)
    scale=np.maximum(norm.std(axis=0,dtype=np.float64),.001).astype(np.float32)
    del norm
    if view=="energy":scale[16:]=np.inf
    if view=="spectrum":scale[32:]=np.inf
    seqs=[]
    for x,y in train_set:
        seqs.append((np.clip((x-mean)/scale,-6,6),y))
    freq=np.array([len(x)-length-CONTEXT+1 for x,_ in seqs])
    weights=np.array([.45,1.,3.],dtype=np.float32)
    params=init(rng,len(mean))
    moment=[np.zeros_like(v) for v in params]
    square=[np.zeros_like(v) for v in params]
    costs=[]
    start=time.perf_counter()
    jitter=np.random.default_rng(seed+1)
    for i in range(steps):
        which=rng.choice(len(seqs),batch,p=freq/freq.sum())
        at=rng.integers(0,freq[which])
        xb=np.stack([seqs[k][0][a:a+length+CONTEXT] for k,a in zip(which,at)])
        if view=="gain":
            # Multiplicative gain is additive in the power logarithm.
            gain=jitter.uniform(-2.,2.,size=(batch,1,1))
            slope=jitter.uniform(-1.,1.,size=(batch,1,1))*np.linspace(-1,1,16)
            xb[:,:,:16]+=(gain+slope)/scale[:16]
            np.clip(xb,-6,6,out=xb)
        y=np.stack([seqs[k][1][a+CONTEXT-lag:a+CONTEXT-lag+length] for k,a in zip(which,at)])
        cache=[]
        p=forward(params,xb,cache=cache)
        out=p.reshape(-1,3)
        idx=(np.arange(y.size),y.reshape(-1))
        costs.append(-np.log(np.maximum(out[idx],1.e-9)).mean())
        out[idx]-=1.
        grad=gradient(params,cache,p*weights[y][:,:,None]/y.size)
        lr=.0025*(1-.8*i/steps)*(1-.999**(i+1))**.5/(1-.9**(i+1))
        for w,g,m,v in zip(params,grad,moment,square):
            m*=.9
            m+=.1*g
            v*=.999
            v+=.001*g*g
            w-=lr*m/(np.sqrt(v)+1.e-8)
        if not np.isfinite(costs[-1]):raise ValueError("loss")
    report("fit",dict(steps=steps,view=view,lag=lag,train_s=time.perf_counter()-start,
                      weights=sum(w.size for w in params),first=float(np.mean(costs[:30])),last=float(np.mean(costs[-30:]))))
    return params,mean,scale


def infer(net,pcm,ref,lag,view="all",*,extra=None):
    model=Stream(*net,relative_input=view=="relative",extra=extra)
    t=time.perf_counter()
    preds=np.concatenate([model.feed(pcm[i:i+4*HOP]) for i in range(0,len(pcm),4*HOP)])
    elapsed=time.perf_counter()-t
    n=len(preds)
    truth=labels(ref,n)
    # No extrapolation after the final observation. Charge the unobserved tail as misses.
    aligned=np.zeros(n,dtype=np.float32)
    aligned[:n-lag]=preds[lag:,2]
    return aligned,truth,elapsed


def score(y,p,t):
    pred=p>=t
    correct=int(np.sum(pred & (y==2)))
    all_pos=int(np.sum(y==2))
    flags=int(pred.sum())
    fpr=int(np.sum(pred & (y==1)))/max(1,int((y==1).sum()))
    return dict(t=t,hits=correct,flags=flags,actual=all_pos,precision=correct/max(1,flags),
                recall=correct/max(1,all_pos),f1=2*correct/max(1,flags+all_pos),solo_fpr=fpr)


def evaluate(net,tests,lag,view):
    results=[infer(net,*args,lag,view) for args in tests]
    p=np.concatenate([r[0] for r in results])
    y=np.concatenate([r[1] for r in results])
    elapsed=sum(r[2] for r in results)
    report("time",dict(view=view,lag=lag,rtf=elapsed*50/len(p),elapsed=elapsed,frames=len(y)))
    for t in [.20,.30,.40,.50,.60,.70,.80,.90]:
        report(view,dict(lag=lag,**score(y,p,t)))


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("--allow-download",action="store_true",required=True)
    cli.add_argument("--sets",type=int,choices=range(1,5),default=2)
    cli.add_argument("--lag",type=int,choices=[0,5,10],default=5)
    cli.add_argument("--shard",type=int,choices=range(6),default=3)
    args=cli.parse_args()
    print("AMI SDM. Training split only for gradient updates. No data retained.")
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder)
        source=list(training(root,args.sets))
        tests=list(clips(root,True,count=3,start_s=60,end_s=240,shard=args.shard))
        for view in ["all","gain","relative"]:
            weights=train(source,view=view,lag=args.lag)
            evaluate(weights,tests,args.lag,view)


if __name__=="__main__":main()
