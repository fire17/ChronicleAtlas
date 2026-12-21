"""Remove stable gain and spectral coloration with a causal two-time-scale estimate.

Log levels only. EMA state never crosses a recording boundary. An initial
warm-up prevents prior context from leaking across resets.
"""
from __future__ import annotations

import numpy as np


def relative(x,baselines=None):
    """Update each baseline using the new measurements, including the current frame."""
    if not len(x):
        raise ValueError("empty batch")
    if baselines is None:
        baselines=[x[0,:16].astype(np.float64)]*2
    result=[x[:,16:]]
    carry=[]
    for span,s in zip((12.,200.),baselines,strict=True):
        a=1./span
        age=np.arange(1,len(x)+1)
        w=(1-a)**age
        smooth=w[:,None]*(s[None,:]+np.cumsum((a/w)[:,None]*x[:,:16],axis=0))
        carry.append(smooth[-1])
        result.append(x[:,:16]-smooth)
    return np.concatenate(result,axis=1).astype(np.float32),carry


def normalized(x):
    state=None
    out=[]
    for start in range(0,len(x),256):
        y,state=relative(x[start:start+256],state)
        out.append(y)
    return np.concatenate(out)
