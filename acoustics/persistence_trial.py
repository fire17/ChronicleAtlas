"""Ablation of band ownership and temporal phase on the fixed AMI sample."""
from pathlib import Path
import argparse
import tempfile
import numpy as np
from .pattern_trial import training,train,infer,score,clips,report
from .persistence import Persistence


def evaluate(net,examples,name,phase):
    out=[infer(net,pcm,ref,5,"relative",extra=Persistence(phase=phase)) for pcm,ref in examples]
    p,y=[np.concatenate([z[i] for z in out]) for i in (0,1)]
    seconds=sum(t[2] for t in out)
    report("cost",dict(view=name,seconds=seconds,rtf=seconds*50/len(p)))
    for i in range(3):
        pos=slice(i*3,i*3+3)
        p,y=[np.concatenate([z[k] for z in out[pos]]) for k in (0,1)]
        for t in [.50,.60,.70]:
            report(name,dict(shard=i,**score(y,p,t)))


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("--allow-download",action="store_true",required=True)
    cli.parse_args()
    with tempfile.TemporaryDirectory() as path:
        root=Path(path)
        print("AMI SDM CC BY 4.0 / training 0-3, validation 0-2. Existing excerpts. No voice artifacts.")
        sequences=list(training(root,4,extra_factory=Persistence))
        examples=[item for shard in [3,4,5] for item in clips(root,True,shard=shard)]
        for phase,n,name in [(False,78,"bands"),(True,88,"phase")]:
            train_set=[(x[:,:n],y) for x,y in sequences]
            net=train(train_set,view="relative",lag=5)
            evaluate(net,examples,name,phase)


if __name__=="__main__":main()
