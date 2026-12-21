"""Two known talkers, one mixture, small causal spectral dictionaries.

This is an experimental inference aid. A separated estimate must never replace
the observed waveform or serve as evidence of presence on its own.
"""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np

RATE=16000
FRAME=512
HOP=160
WINDOW=np.sqrt(np.hanning(FRAME+2)[1:-1]).astype(np.float32)
EPS=1e-8


def audio(pcm):
    data=np.asarray(pcm,dtype=np.float32)
    if data.ndim!=1 or not np.isfinite(data).all():
        raise ValueError("Expected finite mono samples")
    return data


def frames(samples):
    x=audio(samples)
    pad=(HOP-(x.size+FRAME)%HOP)%HOP
    buf=np.pad(x,(FRAME,FRAME+pad))
    framed=np.lib.stride_tricks.sliding_window_view(buf,FRAME)[::HOP]
    return np.fft.rfft(framed*WINDOW,axis=1).astype(np.complex64)


def synth(spec,n):
    out=np.zeros(FRAME*2+n+HOP,dtype=np.float32)
    weight=np.zeros_like(out)
    window2=WINDOW**2
    y=np.fft.irfft(spec,n=FRAME,axis=1).astype(np.float32)*WINDOW
    for k in range(FRAME):
        ix=slice(k,k+len(y)*HOP,HOP)
        out[ix]+=y[:,k]
        weight[ix]+=window2[k]
    return (out[FRAME:FRAME+n]/np.maximum(weight[FRAME:FRAME+n],EPS)).copy()


def normalize(x):
    return x/np.maximum(np.linalg.norm(x,axis=1,keepdims=True),EPS)


def reference(pcm, size=40, power=.65):
    """Keep a fixed number of prototypes irrespective of anchor duration."""
    if not 4<=size<=128 or not .25<=power<=1.:
        raise ValueError("Unsupported reference shape")
    samples=audio(pcm)
    if samples.size>RATE*30:
        raise ValueError("Use a short independently supported anchor")
    m=np.abs(frames(samples))
    energy=np.linalg.norm(m,axis=1)
    voiced=m[energy>max(.015,float(np.percentile(energy,90))*.12)]
    if voiced.shape[0]<max(80,size):
        raise ValueError("Too little clean speech")
    x=normalize(voiced**power)
    # Temporal quantile seeds omit single-frame outliers. Lloyd iterations in angular space.
    centroids=x[np.arange(size)*len(x)//size].copy()
    for _ in range(6):
        membership=(x@centroids.T).argmax(axis=1)
        means=np.zeros_like(centroids)
        np.add.at(means,membership,x)
        ok=means.max(axis=1)>0
        centroids[ok]=normalize(means[ok])
    return centroids


@dataclass(frozen=True)
class Pair:
    dictionary: np.ndarray
    gram: np.ndarray
    power: float
    common: float

    @classmethod
    def fit(cls,a,b,*,size=40,power=.65):
        left,right=[reference(pcm,size,power) for pcm in (a,b)]
        dictionary=np.concatenate([left,right])
        gram=dictionary@dictionary.T
        nearest=gram[:size,size:].max(axis=0).mean()+gram[:size,size:].max(axis=1).mean()
        if nearest>=1.9999:
            raise ValueError("Anchors appear indistinguishable")
        return cls(dictionary,gram,power,float(nearest/2))

    def mask(self,magnitude,*,steps=5,temperature=8.,exponent=1.25):
        """Each row depends only on one 32 ms frame and previous clean references."""
        if not 0<=steps<=20 or not 0<temperature<=64 or not .1<=exponent<=4:
            raise ValueError("Invalid projection settings")
        observations=normalize(magnitude**self.power)
        similarity=observations@self.dictionary.T
        weights=np.exp(temperature*(similarity-similarity.max(axis=1,keepdims=True)))
        weights/=np.maximum(weights.sum(axis=1,keepdims=True),EPS)
        # Positive multiplicative updates with fixed basis. The soft initial weights
        # discourage unrelated phonemes and preserve left/right symmetry.
        for _ in range(steps):
            weights*=similarity/np.maximum(weights@self.gram+.008,EPS)
        half=len(self.dictionary)//2
        a=weights[:,:half]@self.dictionary[:half]
        b=weights[:,half:]@self.dictionary[half:]
        a**=(exponent/self.power)
        b**=(exponent/self.power)
        return (a+EPS*.5)/(a+b+EPS)

    def separate(self,pcm,**options):
        """Resolve clips up to 30s. The original signal equals the sum of both outputs."""
        samples=audio(pcm)
        if not 0<len(samples)<=RATE*30:
            raise ValueError("Use bounded clips")
        spec=frames(samples)
        mask=self.mask(np.abs(spec),**options)
        estimate=synth(mask*spec,len(samples))
        return estimate,samples-estimate
