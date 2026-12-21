"""Checks confined to a suspected overlapping region inside a longer separation context."""
from __future__ import annotations
from dataclasses import dataclass
import numpy as np
from .separate import Split,normalized


@dataclass(frozen=True)
class Region:
    accepted:bool
    reason:str
    joint_ms:int
    similarity:float
    floor:float
    leakage:float


def check(split:Split, mix, start:int, end:int) -> Region:
    """Compare both views in-place, retaining the original window's channel permutation.

    A voice active in the background context but absent from the target can
    receive a correct embedding label for a word that it never spoke. Never
    realign the output channels using the target itself after a slot swap.
    """
    x=np.asarray(mix,dtype=np.float32)
    if (x.ndim!=1 or split.a.shape!=split.b.shape or split.a.shape!=(2,len(x))
        or not (type(start) is int and type(end) is int and 0<=start<end<=len(x))
        or not all(np.isfinite(v).all() for v in (x,split.a,split.b))):
        raise ValueError("Unaligned region")
    if not split.usable() or end-start<2560:
        return Region(False,"context",0,0,0,0)
    a,b=split.a[:,start:end],split.b[:,start:end]
    cross=normalized(a)@normalized(b).T
    low=float(min(cross[0,0],cross[1,1]))
    leak=float(max(abs(cross[0,1]),abs(cross[1,0])))
    power=float(np.mean(x[start:end]**2))
    step=320
    samples=(end-start)//step*step
    # A frame must have simultaneous energy in both channels and both contexts.
    energy=np.stack([np.mean(v[:,:samples].reshape(2,-1,step)**2,axis=2) for v in (a,b)])
    floor=float(np.sqrt(energy.mean(axis=2).min()/max(1.e-12,power)))
    present=energy.min(axis=(0,1))>=max(power*.0025,1.e-9)
    joint_ms=20*int(present.sum())
    reason="ok"
    if power<1.e-9 or floor<.12:
        reason="weak"
    elif low<.73 or leak>.34:
        reason="cross"
    elif joint_ms<max(120,(end-start)//80):
        reason="sparse"
    return Region(reason=="ok",reason,joint_ms,low,floor,leak)
