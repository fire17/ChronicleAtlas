"""Conditional 200-ms estimates for simultaneous speech by a previously established pair.

The two estimators share a single STFT. Use the output only for review ordering.
This does not infer the speaker count or resolve a token to one member of a pair.
"""
from dataclasses import dataclass
import numpy as np
from .projection import Pair, RATE, HOP, FRAME, WINDOW, EPS, audio
from .pair_score import Score, blocks, describe, N


@dataclass(frozen=True)
class Gate:
    pair: Pair
    score: Score

    @classmethod
    def fit(cls, a, b):
        return cls(Pair.fit(a,b,size=64), Score.fit(a,b))

    def components(self, pcm):
        signal=audio(pcm)
        if len(signal)>30*RATE:
            raise ValueError("Use bounded clips")
        data=blocks(signal)
        if not len(data):
            return np.empty((0,2),dtype=np.float32)
        frames=np.lib.stride_tricks.sliding_window_view(data,FRAME,axis=1)[:,::HOP]
        mag=np.abs(np.fft.rfft(frames*WINDOW,axis=2)).astype(np.float32)
        coeff=describe(mag[:,:,1:])@self.score.w+self.score.intercept
        mask=self.pair.mask(mag.reshape(-1,FRAME//2+1)).reshape(len(data),N,-1)
        left=np.sum(np.square(mag*mask),axis=(1,2))
        right=np.sum(np.square(mag*(1.-mask)),axis=(1,2))
        projected=(left-right)/np.maximum(left+right,EPS)
        values=np.stack([projected,np.clip(coeff,-1.,1.)],axis=1)
        values[np.mean(data**2,axis=1)<=1.e-8]=0.
        return values

    @staticmethod
    def pick(values):
        projected,regression=values.T
        consensus=(np.abs(projected)>1/3)&(projected*regression>0)&(np.abs(regression)>.2)
        return np.where(consensus,np.sign(projected),0).astype(np.int8)
