"""Speaker claims in a target interval surrounded by potentially misleading context."""
import argparse
from collections import Counter,defaultdict
import tempfile,time
from pathlib import Path
import numpy as np

from .separate_trial import vec,encoder,fetch_encoder,fetch,FILES,HELD,MORE,FOURTH,report,sources
from .separate import MODELS,Separator,consistency,assign,normalized
from .target import check
from speech.short_bench import excerpt


def rms(x):
    return float(np.sqrt(np.mean(x*x)))


def room(x,seed):
    # A direct sound plus deterministic early reflections. These fixtures are
    # deliberately modest and cannot establish performance in a real room.
    rng=np.random.default_rng(seed)
    out=x.copy()
    for t in [11,17,43,61,84,103,127,162,219]:
        delay=16*t
        out[delay:]+=x[:-delay]*(rng.choice([-1.,1.])*.35*np.exp(-t/92))
    return out.astype("float32")


def cases(voices):
    for i,reader in enumerate(voices):
        ids=[i,(i+1)%len(voices),(i+2)%len(voices)]
        a=excerpt(reader[1][0],3900)
        b=excerpt(voices[ids[1]][2][0],3900)
        n=min(len(a),len(b))
        if n<28800: raise ValueError("Fixture too short")
        x,y=a[:n].copy(),b[:n].copy()
        y*=rms(x)/max(1.e-6,rms(y))
        rng=np.random.default_rng(412+i)
        for case in ["long","late","short","phone","single","gap","alternating","replacement"]:
            left,right=x.copy(),y.copy()
            width={"short":400,"late":820,"phone":600}.get(case,1100)*16
            start=(n-width)//2
            end=start+width
            if case in ("short","phone","replacement"):
                sample=excerpt(y,width//16)
                if case=="phone":
                    sample=np.convolve(sample,np.ones(5)/5,mode="same").astype("float32")*.45
                right.fill(0)
                right[start:end]=sample
            if case=="single":right.fill(0)
            if case=="late":
                right[:start]=0
                left[end:]=0
            if case=="gap":right[start:end]=0
            if case=="alternating":
                right[:n//2]=0
                left[n//2:]=0
            if case=="replacement":
                # The voice in the context is absent from the center.
                extra=excerpt(voices[ids[2]][1][0],width//16)
                left[start:end]=extra
            left,right=room(left,2*i),room(right,2*i+1)
            noise=rng.standard_normal(n).astype("float32")*rms(x)*.042
            yield case,ids,left,right,noise,start,end


def trial(voices,worker,encoders):
    summaries=defaultdict(Counter)
    profiles=[np.stack([vec(e,v[0][0]) for v in voices]) for e in encoders]
    elapsed=seconds=0.
    for case,ids,x,y,noise,a,b in cases(voices):
        mix=x+y+noise
        t=time.perf_counter()
        split=worker.compare(mix)
        elapsed+=time.perf_counter()-t
        seconds+=len(mix)/16000
        region=check(split,mix,a,b)
        score=summaries[case]
        score.update(tests=1,stable=int(split.usable()),region=int(region.accepted))
        if not split.usable():continue
        views=[np.stack([np.stack([vec(e,s) for s in z]) for z in (split.a,split.b)]) for e in encoders]
        roster=[p[ids] for p in profiles]
        labels=assign(roster,views)
        # A held-out active speaker must remain unknown.
        without=assign([p[[0,2]] for p in roster],views)
        # Score channel order on the test region, never on the easier full window.
        refs=np.stack([x[a:b],y[a:b]])
        order,corr=consistency(refs,split.a[:,a:b])
        # Independent score on the target alone, never the surrounding context.
        # For the small controls the target can be just 400 ms. Keep an explicit
        # count for unsupported inputs. No padding with adjacent voices.
        local=[]
        if region.accepted:
            t=time.perf_counter()
            for e in encoders:
                try:
                    v=np.stack([np.stack([vec(e,s[a:b]) for s in z]) for z in (split.a,split.b)])
                except ValueError:
                    break
                local.append(v)
            score["crop_ms"]+=int((time.perf_counter()-t)*1000)
        tests=[("base",labels,without)]
        if region.accepted:
            tests.append(("local",labels,without))
            if len(local)==len(views):
                score["encoded_local"]+=1
                for strategy,level,gap in [("inside",.43,.105),("guard",.32,.06)]:
                    agree=assign(roster,local,minimum=level,margin=gap)
                    smaller=assign([p[[0,2]] for p in roster],local,minimum=level,margin=gap)
                    confirmed=[k if k==j else -1 for k,j in zip(labels,agree)]
                    reduced=[k if k==j else -1 for k,j in zip(without,smaller)]
                    tests.append((strategy,confirmed,reduced))
        for lane,labels,without in tests:
            if case in ("single","gap","alternating"):
                # Neither side should be treated as a simultaneous pair.
                score[lane+"_pair_on_control"]+=int(min(labels)>=0)
                score[lane+"_single_on_control"]+=int(max(labels)>=0)
            if case in ("single","gap"):
                score[lane+"_absent_claim"]+=int(1 in labels)
                continue
            if case=="alternating":continue
            expected=[2 if case=="replacement" else 0,1]
            for i,k in enumerate(order):
                guess=labels[k]
                if guess>=0:
                    score[lane+"_assigned"]+=1
                    score[lane+"_wrong"]+=int(guess!=expected[i])
                    score[lane+"_poor_signal"]+=int(abs(corr[i])<.50)
            score[lane+"_withheld_claim"]+=int(without[order[1]]>=0)
    for case,row in summaries.items():report("region-"+case,dict(row))
    report("cost",dict(seconds=seconds,rtf=elapsed/seconds))


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--split",choices=["initial","held","more","fourth"],required=True)
    p.add_argument("--allow-download",action="store_true",required=True)
    args=p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        name,url,size,sha=MODELS["clean"]
        worker=Separator(fetch(root/name,url,size,sha,True).read_bytes(),model="clean",threads=1)
        encoders=[encoder(fetch_encoder(root,e,True),1) for e in ("campplus","titanet")]
        voices=sources(root,dict(initial=FILES,held=HELD,more=MORE,fourth=FOURTH)[args.split])
        trial(voices,worker,encoders)

if __name__=="__main__":main()
