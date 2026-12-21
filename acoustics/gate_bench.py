"""Frozen pair-gate evaluation across three disjoint sets of public readers."""
from __future__ import annotations
import argparse
import tempfile
import time
from pathlib import Path
import numpy as np
from .trial import scenes, block_energy, FILES, HELD, FURTHER, sources
from .gate import Gate, RATE
from speech.smoke import report


def stats(rows, method):
    projected,regressed=rows[:,:2].T
    if method=="projected":
        picks=np.sign(projected)*(np.abs(projected)>1/3)
    elif method=="regression":
        picks=np.sign(regressed)*(np.abs(regressed)>.2)
    elif method=="gate":
        picks=Gate.pick(rows[:,:2])
    else:
        raise ValueError("Unknown estimator")
    chosen=picks!=0
    reference=rows[:,2]
    eligible=reference!=0
    decisions=int((chosen&eligible).sum())
    errors=int((chosen&eligible&(picks!=reference)).sum())
    return dict(eligible=int(eligible.sum()),assigned=decisions,wrong=errors,
                conditional_error=errors/max(1,decisions),coverage=decisions/max(1,int(eligible.sum())),
                tied=int((~eligible).sum()),called_when_tied=int((chosen&~eligible).sum()))


def evaluate(voices):
    rows=[]
    unknown=[]
    seconds=latency=0.
    fitted={}
    for kind,anchors,a,b in scenes(voices):
        token=tuple(map(id,anchors))
        if token not in fitted:
            model=fitted[token]=Gate.fit(*anchors)
            # A gate that assumes two known speakers is also shown a stranger.
            unseen=next(v[1][0] for v in voices if id(v[0][0]) not in token)[:RATE*5]
            energy=block_energy(unseen)
            unknown.extend(model.pick(model.components(unseen))[energy>energy.max()*.025])
        mix=a+b
        gate=fitted[token]
        start=time.perf_counter()
        estimates=gate.components(mix)
        latency+=time.perf_counter()-start
        seconds+=len(mix)/RATE
        x,y=map(block_energy,(a,b))
        audible=x+y>.025*(x+y).max()
        target=np.where((x>=2*y)|(y>=2*x),np.sign(x-y),0.)
        rows.append((kind,np.column_stack([estimates,target])[audible]))
    all_rows=np.concatenate([r for _,r in rows])
    report("resources",dict(windows=len(rows),readers=len(voices),rtf=latency/seconds,
                            basis_bytes=gate.pair.dictionary.nbytes+gate.pair.gram.nbytes+gate.score.w.nbytes,
                            other_voice_windows=len(unknown),other_voice_called=int(np.count_nonzero(unknown))))
    for method in ["projected","regression","gate"]:
        report(method,stats(all_rows,method))
    for kind in ["equal","quiet","late"]:
        report("gate-"+kind,stats(np.concatenate([r for k,r in rows if k==kind]),"gate"))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--allow-download",action="store_true",required=True)
    p.add_argument("--split",choices=["development","additional","third"],required=True)
    a=p.parse_args()
    manifests={"development":FILES,"additional":HELD,"third":FURTHER}
    ids=[k.split("/")[-1].split("-")[0] for v in manifests.values() for k in v]
    groups=[{k.split("/")[-1].split("-")[0] for k in v} for v in manifests.values()]
    if sum(map(len,groups))!=len(set(ids)):
        raise ValueError("Reader overlap between splits")
    with tempfile.TemporaryDirectory() as tmp:
        evaluate(sources(Path(tmp),manifests[a.split]))
