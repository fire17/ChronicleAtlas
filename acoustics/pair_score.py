"""A disposable, speaker-pair-specific energy estimator for overlap review.

Fit on *separate* confirmed reference utterances only. This model assumes exactly
two known voices. It is unsafe for presence detection or naming new speakers.
"""
from dataclasses import dataclass
import numpy as np
from .projection import audio, EPS, FRAME, RATE, WINDOW, HOP

BLOCK = 3200
N = 1+(BLOCK-FRAME)//HOP


def blocks(x,stride=BLOCK):
    data=audio(x)
    if len(data)<BLOCK:
        return np.zeros((0,BLOCK),dtype=np.float32)
    return np.lib.stride_tricks.sliding_window_view(data,BLOCK)[::stride]


def features(clips):
    """One non-overlapping 200 ms decision. No lookahead into the next block."""
    m=np.lib.stride_tricks.sliding_window_view(clips,FRAME,axis=1)[:,::HOP,:]
    mag=np.abs(np.fft.rfft(WINDOW*m,axis=2))[:,:,1:].astype(np.float32)
    return describe(mag)


def describe(mag):
    power=mag*mag
    scaled=power/np.maximum(power.mean(axis=2,keepdims=True),EPS)
    # 32-ms harmonics plus octave-like band statistics. All features invariant to
    # the same gain applied to both speakers, to within the silence floor.
    spec=np.log1p(4*scaled)
    bands=np.log1p(scaled.reshape(len(mag),N,32,8).mean(axis=3))
    base=spec.mean(axis=1)
    level=base.reshape(len(mag),64,4).mean(axis=2)
    peak=(base-np.repeat(level,4,axis=1))[:,:64]
    cep=np.fft.irfft(spec,axis=2).astype(np.float32).mean(axis=1)[:,40:201:4]
    return np.concatenate([level,peak,bands.std(axis=1),cep],axis=1)


def anchors(signal):
    clips=blocks(audio(signal)[:RATE*14],stride=800)
    if not len(clips):
        raise ValueError("Short anchor")
    energy=np.sqrt(np.mean(clips*clips,axis=1))
    voiced=energy>max(.0002,float(np.percentile(energy,80))*.24)
    if voiced.sum()<15:
        raise ValueError("Insufficient reference activity")
    return clips[voiced]/energy[voiced,None]


def synth_pairs(left,right,n,seed):
    """Generate temporary 200ms reference mixtures only in memory."""
    rng=np.random.default_rng(seed)
    balance=np.linspace(-1,1,n,dtype=np.float32)
    balance[:n//10]=-1.
    balance[-(n//10):]=1.
    x=left[rng.integers(len(left),size=n)]
    y=right[rng.integers(len(right),size=n)]
    signs=rng.choice([-1.,1.],size=(n,1)).astype(np.float32)
    mixed=x*np.sqrt((1+balance[:,None])*.5) + signs*y*np.sqrt((1-balance[:,None])*.5)
    pieces=[features(chunk) for chunk in np.array_split(mixed,max(1,n//48))]
    return np.concatenate(pieces),balance


@dataclass(frozen=True)
class Score:
    w: np.ndarray
    intercept: float
    reference_gap: float

    @classmethod
    def fit(cls,a,b,*,n=288,reg=.5,seed=42,synthetic=True):
        if not 40<=n<=1024 or not .01<=reg<=10:
            raise ValueError("Invalid compute budget")
        left,right=anchors(a),anchors(b)
        if np.array_equal(left,right):
            raise ValueError("Ambiguous pair")
        if synthetic:
            x,y=synth_pairs(left,right,n,seed)
        else:
            x=np.concatenate([features(left),features(right)])
            y=np.concatenate([np.ones(len(left)),-np.ones(len(right))])
        # Scale once. Fold all means and normalization into the final coefficients.
        mean=x.mean(axis=0,dtype=np.float64)
        scale=np.maximum(x.std(axis=0,dtype=np.float64),1e-5)
        z=(x-mean)/scale
        cov=z.T@z/len(z)
        w=np.linalg.solve(cov+np.eye(cov.shape[0])*reg,z.T@y/len(z))/scale
        g=np.mean(x[y>.8]@w)-np.mean(x[y<-.8]@w)
        return cls(w.astype(np.float32),float(-(mean@w)),float(g))

    def predict(self,pcm):
        signal=audio(pcm)
        if len(signal)>RATE*30:
            raise ValueError("Use bounded clips")
        clips=blocks(signal)
        if len(clips)==0:
            return np.zeros(0,dtype=np.float32)
        values=features(clips)@self.w+self.intercept
        return np.where(np.mean(clips**2,axis=1)>1.e-8,np.clip(values,-1.,1.),0.)
