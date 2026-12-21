"""Report risk flags on public single-mic meeting audio. No voice artifacts are published."""
import argparse
from collections import Counter,defaultdict
from pathlib import Path
import tempfile
import time
import numpy as np

from .harmonics import RATE, N, HOP, scan, stable
from speech.meetings import clips, simultaneous
from speech.smoke import report


def mask(times,intervals):
    out=np.zeros(len(times),dtype=bool)
    for a,b,*_ in intervals:
        out[(times>=a)&(times<b)]=True
    return out


def measure(totals,marks,both,solo,thresholds):
    for t in thresholds:
        yes=marks>=t
        totals[t].update(overlap=int(both.sum()),alone=int(solo.sum()),total=len(yes),
                         hits=int((yes&both).sum()),false=int((yes&solo).sum()),flags=int(yes.sum()))


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--allow-download",action="store_true",required=True)
    p.add_argument("--shard",type=int,choices=range(6),default=0)
    p.add_argument("--start",type=int,default=60)
    a=p.parse_args()
    print("AMI SDM, CC BY 4.0. 64 ms trailing spectral window. 20 ms step, 32 ms from center.")
    print("A flag tests for multiple harmonic patterns. No speakers or words inferred.")
    with tempfile.TemporaryDirectory() as tmp:
        totals={k:defaultdict(Counter) for k in ("single_frame","three_frames")}
        elapsed=0.
        duration=0.
        for pcm,ref in clips(Path(tmp),True,count=3,start_s=a.start,end_s=a.start+180,shard=a.shard):
            begin=time.perf_counter()
            result=scan(pcm)
            checked=stable(result)
            elapsed+=time.perf_counter()-begin
            duration+=len(pcm)/RATE
            times=(np.arange(len(result))*HOP+N//2)*(1000/RATE)
            both=mask(times,simultaneous(ref))
            solo=mask(times,ref)&~both
            for key,marks in (("single_frame",result[:,2]),("three_frames",checked)):
                measure(totals[key],marks,both,solo,(.01,.02,.04,.06,.08,.10,.12,.15,.20))
        report("time",dict(shard=a.shard,seconds=duration,elapsed=elapsed,rtf=elapsed/duration))
        for k,groups in totals.items():
            for t,row in groups.items():
                report(k,dict(threshold=t,precision=row["hits"]/max(1,row["flags"]),
                              recall=row["hits"]/max(1,row["overlap"]),
                              solo_fpr=row["false"]/max(1,row["alone"]),**row))


if __name__=="__main__":
    main()
