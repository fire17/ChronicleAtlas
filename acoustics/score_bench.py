"""Check if disposable calibration on solo recordings can localize known voice dominance."""
import argparse
from pathlib import Path
import tempfile
import time
import numpy as np
from speech.smoke import report
from speech.readers import sources,FILES
from speech.reader_extra import FILES as HELD
from speech.reader_third import FILES as FINAL
from .trial import scenes,block_energy
from .pair_score import RATE,Score


def evaluate(group,settings):
    outcomes=[]
    fit_times=[]
    calls=[]
    elapsed=seconds=0.
    seen={}
    for kind,tracks,a,b in scenes(group):
        key=tuple(id(t) for t in tracks)
        if key not in seen:
            start=time.perf_counter()
            seen[key]=Score.fit(*tracks,**settings)
            fit_times.append(1000*(time.perf_counter()-start))
        model=seen[key]
        start=time.perf_counter()
        p=model.predict(a+b)
        elapsed+=time.perf_counter()-start
        seconds+=len(a)/RATE
        x,y=block_energy(a),block_energy(b)
        strong=(x+y)>.025*(x+y).max()
        eligible=strong&((x>=2*y)|(y>=2*x))
        for i in np.flatnonzero(eligible):
            outcomes.append((kind, p[i], float(np.sign(x[i]-y[i]))))
        if kind=='equal':
            for audio,expected in [(a,1.),(b,-1.)]:
                q=model.predict(audio)
                e=block_energy(audio)
                calls.extend(q[e>.025*e.max()]*expected)
    return outcomes,dict(fit_ms=np.mean(fit_times).item(),rtf=elapsed/seconds,weight_bytes=model.w.nbytes,
                         solo_wrong=int((np.array(calls)<-.35).sum()),solo_eligible=len(calls),
                         solo_decided=int((np.abs(calls)>.35).sum()))


def at_threshold(rows,threshold):
    values=np.array([p*sgn for _,p,sgn in rows])
    used=int((np.abs(values)>threshold).sum())
    wrong=int((values < -threshold).sum())
    return dict(threshold=threshold,eligible=len(values),called=used,wrong=wrong,
                coverage=used/max(1,len(values)),conditional_error=wrong/max(1,used))


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--allow-download",action="store_true",required=True)
    p.add_argument("--split",choices=["development","held","final"],default="development")
    args=p.parse_args()
    if args.split!="development":
        raise ValueError("Freeze first")
    with tempfile.TemporaryDirectory() as tmp:
        group=sources(Path(tmp),dict(development=FILES,held=HELD,final=FINAL)[args.split])
        for name,config in [("solo",dict(synthetic=False)),("small",dict(n=128)),
                            ("mixtures",{}),("large",dict(n=640,reg=.18))]:
            values,details=evaluate(group,config)
            report(name,details)
            for th in (.10,.20,.35,.5,.7):
                report(name,at_threshold(values,th))
            for case in ("equal","quiet","late"):
                report(name+"_"+case,at_threshold([q for q in values if q[0]==case],.35))


if __name__=="__main__":
    main()
