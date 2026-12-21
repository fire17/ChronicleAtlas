"""Publish aggregate results only. Seeds are fixed across iterations in Actions."""
from statistics import mean,stdev
import os
from speech.benchmark import LastMatch,fixture,evaluate
from speech.core import Registry
seeds=list(map(int,os.environ["SEEDS"].split()))
assert len(set(seeds))>=12
for name, cls in [('reference', LastMatch), ('candidate', Registry)]:
    results=[evaluate(cls(),fixture(s)) for s in seeds]
    print(name,'paired independent synthetic sessions:',len(results))
    for key in results[0]:
        values=[row[key] for row in results]
        print(f'{name}_{key}: {mean(values):.6f} (sd {stdev(values):.6f})')
