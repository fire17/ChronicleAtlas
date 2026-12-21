"""Public paired-reader trial for a provisional source attribution hypothesis."""
from __future__ import annotations
import argparse
import tempfile
import time
from pathlib import Path
import numpy as np
from speech.readers import sources,FILES
from speech.reader_extra import FILES as HELD
from speech.reader_third import FILES as FURTHER
from speech.short_bench import excerpt
from speech.smoke import report
from .projection import RATE,Pair


def db(value):
    return 10*np.log10(max(float(value),1e-12))


def si_sdr(y,target):
    t=target-np.mean(target)
    s=y-np.mean(y)
    p=t*(np.dot(s,t)/np.dot(t,t))
    return db(np.dot(p,p))-db(np.dot(s-p,s-p))


def block_energy(x,block=3200):
    y=x[:len(x)//block*block].reshape(-1,block)
    return np.mean(y*y,axis=1)


def dominance(clean,estimated):
    """Count confident calls on frames with at least 3 dB of reference dominance."""
    a,b=map(block_energy,clean)
    x,y=map(block_energy,estimated)
    audible=(a+b)>.025*float((a+b).max())
    unique=audible & ((a>=2*b)|(b>=2*a))
    decide=unique & ((x>=2*y)|(y>=2*x))
    return int(unique.sum()),int(decide.sum()),int((decide & ((x>y)!=(a>b))).sum())


def scenes(voices):
    rng=np.random.default_rng(361)
    # Enrollment material is a separate utterance for each talker.
    for i,reader in enumerate(voices):
        for gap in (1,len(voices)//2):
            peer=voices[(i+gap)%len(voices)]
            refs=[reader[0][0],peer[0][0]]
            left=excerpt(reader[1][0],3600)
            right=excerpt(peer[2][0],3600)
            n=min(len(left),len(right))
            left,right=left[:n],right[:n]
            for kind in ("equal","quiet","late"):
                a=left.copy()
                b=right.copy()
                if kind=="quiet":
                    b=np.convolve(b,np.ones(4)/4,mode="same").astype(np.float32)*.48
                if kind=="late":
                    b[:n//3]=0
                    a[2*n//3:]=0
                if rng.integers(2):
                    a,b=b,a
                    anchors=refs[::-1]
                else:
                    anchors=refs
                yield kind,anchors,a,b


def trial(voices,settings):
    results=[]
    for kind,anchors,a,b in scenes(voices):
        t=time.perf_counter()
        pair=Pair.fit(*anchors,size=settings.get("size",40),power=settings.get("power",.65))
        fitted=time.perf_counter()
        x,y=pair.separate(a+b,**{k:v for k,v in settings.items() if k not in ("size","power")})
        elapsed=time.perf_counter()-fitted
        inc=[si_sdr(z,m)-si_sdr(a+b,m) for z,m in ((x,a),(y,b))]
        cross=si_sdr(x,b)+si_sdr(y,a)
        normal=si_sdr(x,a)+si_sdr(y,b)
        n,d,w=dominance((a,b),(x,y))
        leakage=[]
        for idx,src in enumerate((a,b)):
            other=pair.separate(src,**{k:v for k,v in settings.items() if k not in ("size","power")})[1-idx]
            leakage.append(db(np.dot(other,other))-db(np.dot(src,src)))
        results.append(dict(kind=kind,gain=inc,identity=normal>cross,ref=n,assigned=d,wrong=w,
                           leakage=leakage,fit_ms=(fitted-t)*1000,rtf=elapsed/(len(a)/RATE),
                           bytes=pair.dictionary.nbytes+pair.gram.nbytes))
    return results


def metrics(results):
    def sumkey(k):return sum(r[k] for r in results)
    gain=np.array([v for r in results for v in r["gain"]])
    return dict(pairs=len(results),source_gain_db=float(gain.mean()),p10_db=float(np.quantile(gain,.1)),
        worse=int((gain<0).sum()),order_correct=int(sumkey("identity")),eligible=sumkey("ref"),
        assigned=sumkey("assigned"),wrong=sumkey("wrong"),assignment_coverage=sumkey("assigned")/max(1,sumkey("ref")),
        error_rate=sumkey("wrong")/max(1,sumkey("assigned")),
        solo_leakage_db=float(np.median([r["leakage"] for r in results])),
        fit_ms=float(np.mean([r["fit_ms"] for r in results])),
        rtf=float(np.mean([r["rtf"] for r in results])),basis_bytes=results[0]["bytes"])


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--allow-download",action="store_true",required=True)
    parser.add_argument("--split",choices=("development","held","final"),default="development")
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        group=sources(Path(tmp),dict(development=FILES,held=HELD,final=FURTHER)[args.split])
        candidates=[("small",dict(size=24)),("broad",dict(size=64)),("two",dict(size=40,steps=2)),
                    ("narrow",dict(size=48,steps=7,power=.85,temperature=16,exponent=.9)),
                    ("direct",dict(size=40,steps=0))]
        if args.split!="development":
            raise ValueError("Hold-out policy must be fixed before use")
        for name,config in candidates:
            records=trial(group,config)
            report(name,metrics(records))
            for kind in ("equal","late","quiet"):
                report(name+"-"+kind,metrics([r for r in records if r["kind"]==kind]))


if __name__=="__main__":main()
