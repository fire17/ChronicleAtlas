"""Experimental single-channel co-voicing detector. No speaker identities.

Input normalized mono float samples at 16 kHz. A 64 ms causal window emits
one score every 20 ms, timestamped at the window center. Scores aren't probabilities.
"""
from __future__ import annotations
import numpy as np

N=1024
HOP=320
RATE=16000
FFT=2048
BLOCK=32
HZ=np.arange(76,335,2,dtype=np.float32)
BINS=slice(13,389)
WINDOW=np.hanning(N).astype(np.float32)
FREQ=np.fft.rfftfreq(FFT,1./RATE)[BINS].astype(np.float32)
DIFF=np.abs(FREQ[None,:]-HZ[:,None]*np.rint(FREQ[None,:]/HZ[:,None]))
COS=np.cos((2*np.pi)*DIFF/HZ[:,None]).astype(np.float32)
# Suppress the peak of a 64 ms Hann main lobe before finding the second pitch.
REMAINS=np.clip((DIFF-13)/18,0,1)
RATIO=HZ[:,None]/HZ[None,:]
GAP=np.maximum(RATIO,1/RATIO)
ALLOW=(GAP>=1.10)&(np.abs(GAP-np.rint(GAP))>.06)


def _bands(power):
    """Local spectral equalization with a global floor to attenuate empty bands."""
    total=power.sum(axis=1,keepdims=True)
    prefix=np.cumsum(np.pad(power,((0,0),(24,25))),axis=1,dtype=np.float64)
    local=(prefix[:,49:]-prefix[:,:-49]).astype(np.float32)
    weight=np.sqrt(power/(.012*total+local+1.e-8))
    return weight/np.maximum(weight.sum(axis=1,keepdims=True),1.e-6)


def _dot(rows,basis):
    return np.einsum("ij,ij->i",rows,basis)


def analyze(frames):
    """Score how much of each harmonic pattern survives deletion of the other."""
    if not (frames.ndim==2 and frames.shape[1]==N and 1<=len(frames)<=BLOCK):
        raise ValueError("frame count")
    x=frames.astype(np.float32,copy=False)
    rms=np.sqrt(np.mean(x*x,axis=1))
    spec=np.fft.rfft(x*WINDOW,n=FFT,axis=1)[:,BINS]
    weight=_bands((spec.real**2+spec.imag**2).astype(np.float32))
    first=weight@COS.T
    a=first.argmax(axis=1)
    residual=weight*REMAINS[a]
    second=np.where(ALLOW[a],residual@COS.T,-1.)
    b=second.argmax(axis=1)
    other=weight*REMAINS[b]
    primary=_dot(weight,COS[a])
    # Reject a second pattern explained entirely by holes in the first.
    # Score both on the *original* spectrum as well as the two residuals.
    u,v=_dot(other,COS[a]),_dot(residual,COS[b])
    common=np.minimum(primary,_dot(weight,COS[b]))
    raw=np.minimum(np.minimum(u,v),common)
    score=np.where((rms>.0004)&(primary>.14),np.maximum(0,raw),0)
    return np.column_stack([np.minimum(HZ[a],HZ[b]),np.maximum(HZ[a],HZ[b]),score,primary])


class Tracker:
    """Retain less than one frame between pushes, with no waveform history on disk."""
    def __init__(self):
        self.tail=np.empty(0,dtype=np.float32)

    def feed(self,pcm):
        data=np.asarray(pcm,dtype=np.float32)
        if data.ndim!=1 or len(data)>HOP*BLOCK or not np.isfinite(data).all():
            raise ValueError("Expected a bounded 16 kHz mono PCM chunk")
        x=np.concatenate((self.tail,data))
        if len(x)<N:
            self.tail=x
            return np.empty((0,4),dtype=np.float32)
        frames=np.lib.stride_tricks.sliding_window_view(x,N)[::HOP]
        self.tail=x[HOP*len(frames):].copy()
        return analyze(frames)


def scan(pcm):
    """One pass. The last incomplete analysis window has no estimate."""
    t=Tracker()
    return np.concatenate([t.feed(pcm[i:i+HOP*BLOCK]) for i in range(0,len(pcm),HOP*BLOCK)]
                          or [np.empty((0,4),dtype=np.float32)])


def stable(rows):
    """Three adjacent, independent pitch-pair estimates must both stay near each other."""
    marks=np.zeros(len(rows),dtype=np.float32)
    if len(rows)<3:
        return marks
    matches=np.all(np.abs(np.diff(np.log(rows[:,:2]),axis=0))<.075,axis=1)
    marks[2:]=np.where(matches[:-1]&matches[1:],np.minimum.reduce([rows[i:i+len(rows)-2,2]
                        for i in range(3)]),0)
    return marks
