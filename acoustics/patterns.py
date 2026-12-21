"""Small experimental causal overlap model for normalized mono 16 kHz input.

The reference implementation uses NumPy only. Bound the frame encoder to
32 frames. No sample or label is supplied from beyond the reported latency.
"""
from __future__ import annotations
import numpy as np
from .harmonics import N,HOP,WINDOW,FFT,BINS,FREQ,COS,REMAINS,ALLOW,_bands,_dot

# Energy, changes in spectral envelope, spectral concentration and regularity.
EDGES=np.geomspace(90,3200,17)
POOL=((FREQ[:,None]>=EDGES[:-1])&(FREQ[:,None]<EDGES[1:])).astype(np.float32)
POOL/=POOL.sum(axis=0)
OFFSETS=(1,2,4,8,16)
CONTEXT=2*sum(OFFSETS)
WIDTH=24


def describe(frames,extra=None):
    """Return 16 log energies, 16 peak-to-mean ratios and pitch evidence."""
    spec=np.fft.rfft(frames*WINDOW,FFT,axis=-1)[:,BINS]
    p=(spec.real**2+spec.imag**2).astype(np.float32)
    level=np.log(1.e-7+p@POOL)
    flat=np.log(1.e-7+p)@POOL-level
    normalized=_bands(p)
    comb=normalized@COS.T
    a=np.argmax(comb,axis=1)
    after=normalized*REMAINS[a]
    alt=np.where(ALLOW[a],after@COS.T,-1)
    b=np.argmax(alt,axis=1)
    reverse=normalized*REMAINS[b]
    # A second mass below the primary pitch and a gap at the first trough
    # need not be caused by the same physical speaker.
    scores=np.stack([comb.max(1),alt.max(1),_dot(normalized,COS[b]),_dot(reverse,COS[a]),
                     after.sum(1),reverse.sum(1),comb.std(1),comb.min(1)],axis=1)
    pools=comb.reshape(len(p),26,5).max(axis=2)
    parts=[level,flat,scores,pools]
    if extra is not None:
        parts.append(extra(spec,normalized,a,b))
    return np.concatenate(parts,axis=1)


class Features:
    def __init__(self,extra=None):
        self.tail=np.empty(0,dtype=np.float32)
        self.extra=extra

    def feed(self,x):
        x=np.asarray(x,dtype=np.float32)
        if x.ndim!=1 or len(x)>32*HOP or not np.isfinite(x).all():
            raise ValueError("invalid waveform")
        x=np.concatenate((self.tail,x))
        if len(x)<N:
            self.tail=x
            return np.empty((0,66+(0 if self.extra is None else self.extra.dims)),dtype=np.float32)
        windows=np.lib.stride_tricks.sliding_window_view(x,N)[::HOP]
        self.tail=x[HOP*len(windows):].copy()
        return describe(windows,self.extra)


def features(pcm,extra=None):
    f=Features(extra)
    return np.concatenate([f.feed(pcm[i:i+32*HOP]) for i in range(0,len(pcm),32*HOP)])


def init(rng,dims,width=WIDTH):
    weights=[]
    for ins,outs in [(dims,width)]+[(width*3,width)]*len(OFFSETS)+[(width,3)]:
        weights.append(rng.normal(0,ins**-.5,(ins,outs)).astype(np.float32))
        weights.append(np.zeros(outs,dtype=np.float32))
    return weights


def forward(params,x,*,cache=None):
    """Valid causal temporal convolutions, shared between the trainer and stream."""
    if x.ndim!=3 or x.shape[1]<=CONTEXT:
        raise ValueError("insufficient history")
    if cache is not None:cache.clear()
    for layer,d in enumerate([0,*OFFSETS]):
        if d:x=np.concatenate([x[:,2*d:],x[:,d:-d],x[:,:-2*d]],axis=2)
        y=np.tanh(x@params[layer*2]+params[layer*2+1])
        if cache is not None:cache.append((x,y))
        x=y
    if cache is not None:cache.append((x,None))
    logits=x@params[-2]+params[-1]
    probs=np.exp(logits-logits.max(axis=-1,keepdims=True))
    return probs/probs.sum(axis=-1,keepdims=True)


def gradient(params,cache,dlogits):
    grad=[None]*len(params)
    dy=dlogits
    for layer in reversed(range(len(cache))):
        x,y=cache[layer]
        if y is not None:dy=dy*(1.-y*y)
        flat=dy.reshape(-1,dy.shape[-1])
        grad[layer*2]=x.reshape(-1,x.shape[-1]).T@flat
        grad[layer*2+1]=flat.sum(axis=0)
        if layer:
            dx=dy@params[layer*2].T
            if layer<=len(OFFSETS):
                d=OFFSETS[layer-1]
                dy=np.zeros_like(cache[layer-1][1])
                now,mid,early=np.split(dx,3,axis=-1)
                dy[:,2*d:]+=now
                dy[:,d:-d]+=mid
                dy[:,:-2*d]+=early
            else:
                dy=dx
    return grad


class Stream:
    def __init__(self,params,mean,scale,*,relative_input=False,extra=None):
        self.params=params
        self.mean=mean
        self.scale=scale
        self.audio=Features(extra)
        self.relative_input=relative_input
        self.levels=None
        self.history=np.zeros((CONTEXT,len(mean)),dtype=np.float32)

    def feed(self,pcm):
        x=self.audio.feed(pcm)
        if not len(x):return np.empty((0,3),dtype=np.float32)
        if self.relative_input:
            from .pattern_scale import relative
            x,self.levels=relative(x,self.levels)
        x=np.concatenate((self.history,np.clip((x-self.mean)/self.scale,-6,6)))
        self.history=x[-CONTEXT:].copy()
        return forward(self.params,x[None,:,:])[0]
