"""Public overlap probes. All audio and voice features stay temporary, with aggregate metrics only."""
from __future__ import annotations
import argparse
from collections import Counter
from pathlib import Path
import tempfile
import time
import numpy as np

from speech.embeddings import encoder,extract,fetch_encoder
from speech.models import fetch
from speech.readers import sources,FILES
from speech.reader_extra import FILES as HELD
from speech.reader_third import FILES as MORE
from speech.reader_fourth import FILES as FOURTH
from speech.smoke import report
from .separate import MODELS,Separator,assign,consistency
from .trial import si_sdr,scenes


def vec(engine,x):
    v=extract(engine,np.asarray(x,dtype="float32"))
    if v is None:
        raise ValueError("No reference vector")
    return np.asarray(v,dtype="float32")


def run(voices,worker,encoders,*,sample=False):
    examples=Counter()
    timing=Counter()
    gains=[]
    anchors=[v[0][0] for v in voices]
    ids={id(audio):i for i,audio in enumerate(anchors)}
    profiles=[np.stack([vec(e,s) for s in anchors]) for e in encoders]
    for idx,(kind,enrolled,x,y) in enumerate(scenes(voices)):
        # Two evenly spaced triples per corpus with one equal, one filtered
        # and one late-entry mixture per triple. Always use the full roster.
        if sample and idx//3 not in (0,len(voices)):
            continue
        mix=x+y
        pair=[ids[id(v)] for v in enrolled]
        remaining=next(i for i in range(len(voices)) if i not in pair)
        start=time.perf_counter()
        split=worker.compare(mix)
        timing["separation_s"]+=time.perf_counter()-start
        timing["seconds"]+=len(mix)/16_000
        # Clean target signals are used for scoring only.
        order,_=consistency(np.stack([x,y]),split.a)
        delta=np.array([si_sdr(split.a[order[i]],c)-si_sdr(mix,c) for i,c in enumerate([x,y])])
        gains.extend(delta.tolist())
        examples.update(pairs=1,channels=2,damaged=int((delta<0).sum()))
        if sample:
            report("mixture",dict(kind=kind,agreement=float(min(split.stability)),
                    cross=split.cross,level=split.relative_level,residual=split.residual))
        if split.usable():
            examples.update(kept=2,kept_damaged=int((delta<0).sum()))
            start=time.perf_counter()
            views=[np.stack([np.stack([vec(e,s) for s in channels]) for channels in (split.a,split.b)])
                   for e in encoders]
            # Known pair can include a third enrolled decoy. Test a second roster in which
            # one active voice was never enrolled and must not be assigned to anyone.
            full=assign([v[[*pair,remaining]] for v in profiles],views)
            withheld=assign([v[[pair[0],remaining]] for v in profiles],views)
            timing["embedding_s"]+=time.perf_counter()-start
            for i in range(2):
                k=full[order[i]]
                if k>=0:
                    examples.update(claims=1,wrong=int(k!=i),claimed_damaged=int(delta[i]<0))
            examples.update(stranger_opportunities=1,stranger_claimed=int(withheld[order[1]]>=0))
        if kind=="equal":
            baseline=worker.compare(x)
            examples.update(single_speaker=1,solo_accepted=int(baseline.usable()))
            if baseline.usable():
                solo=[np.stack([np.stack([vec(e,s) for s in channels]) for channels in (baseline.a,baseline.b)])
                      for e in encoders]
                guesses=assign(profiles,solo)
                examples.update(solo_fake_pair=int(min(guesses)>=0),
                                solo_wrong=sum(g>=0 and g!=pair[0] for g in guesses))
    report("paired",dict(examples))
    report("benefit",dict(mean_gain_db=float(np.mean(gains)),median_gain_db=float(np.median(gains)),
                          p10_gain_db=float(np.percentile(gains,10))))
    import resource
    report("timing",dict(peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,**timing,two_pass_rtf=timing["separation_s"]/timing["seconds"]))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download",action="store_true",required=True)
    p.add_argument("--split",choices=["initial","held","more","fourth"],required=True)
    p.add_argument("--model",choices=list(MODELS),default="moss")
    p.add_argument("--sample",action="store_true",help="Six mixtures per set")
    args=p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        name,url,size,sha=MODELS[args.model]
        model=Separator(fetch(root/name,url,size,sha,True).read_bytes(),model=args.model,threads=4 if args.model=="moss" else 1)
        workers=[encoder(fetch_encoder(root,name,True),1) for name in ["campplus","titanet"]]
        voices=sources(root,dict(initial=FILES,held=HELD,more=MORE,fourth=FOURTH)[args.split])
        print("Setup complete",args.model,args.split,len(voices),"sample",args.sample,flush=True)
        run(voices,model,workers,sample=args.sample)


if __name__=="__main__":
    main()
