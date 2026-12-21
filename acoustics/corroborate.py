"""Corroborate time-local speaker proposals without assigning words during overlap.

All caller-provided identities are anonymous, session-local hypothesis indices.
Dense inputs use 10 ms bins. A second run of the same net under a different
chunk policy is a consistency check, not an independent source of truth.
"""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np

UNKNOWN, MULTIPLE = -1, -2


@dataclass(frozen=True)
class Support:
    candidate: int
    primary_s: float
    reference_s: float
    primary_share: float
    reference_share: float
    masked: str


def select(primary, reference, enrolled=None, *, floor_s=3.5, purity=.87):
    """Bind each slot only on sufficiently independent, dominant positive evidence.

    Tables contain seconds of unambiguous speaker support by [slot, profile].
    Enrolled voice matches may veto a result but cannot independently attach it.
    A profile may move between slots. Concurrent slots never imply a single voice.
    """
    if floor_s <= 0 or not .5 < purity <= 1:
        raise ValueError("Invalid coverage or purity guard")
    a,b=np.asarray(primary,float),np.asarray(reference,float)
    e=np.zeros_like(a) if enrolled is None else np.asarray(enrolled,float)
    if a.ndim!=2 or not 1<=a.shape[1]<=256 or a.shape!=b.shape or e.shape!=a.shape:
        raise ValueError("Invalid support matrix")
    if any(not np.isfinite(m).all() or (m<0).any() for m in (a,b,e)):
        raise ValueError("Invalid support value")
    result=[]
    for x,y,z in zip(a,b,e):
        i,j=int(x.argmax()),int(y.argmax())
        left,right=float(x[i]),float(y[j])
        ps,rs=left/max(1e-12,float(x.sum())),right/max(1e-12,float(y.sum()))
        reason=""
        if min(left,right)<floor_s:
            reason="sparse"
        elif i!=j or min(ps,rs)<purity:
            reason="mixed"
        elif z.sum()-z[i]>=max(1.0,.1*z.sum()):
            reason="profile_conflict"
        result.append(Support(UNKNOWN if reason else i,left,right,ps,rs,reason))
    return result


@dataclass(frozen=True)
class Result:
    proposed: int
    reason: str
    support_bins: int
    risk_bins: int
    total_bins: int
    others: tuple[int, ...]


def _array(p):
    x=np.asarray(p,dtype=np.float32)
    if x.ndim!=2 or not 1<=x.shape[1]<=64 or not np.isfinite(x).all() or x.min(initial=0)<0 or x.max(initial=0)>1:
        raise ValueError("Invalid activity")
    return x


def _consensus(scores, mapping, high, low):
    slot=np.asarray(mapping)
    if slot.shape!=(scores.shape[1],) or slot.dtype.kind not in "iu" or np.any(slot<UNKNOWN) or np.any(slot>255):
        raise ValueError("Invalid voice index")
    above=scores>=low
    active=above.sum(axis=1)
    best=scores.argmax(axis=1)
    who=np.where((active==1)&(scores.max(axis=1)>=high),slot[best],UNKNOWN)
    return who,active,above,slot


class Evidence:
    """Build a bounded two-context review window. All outputs remain unverified."""
    def __init__(self,local,longer,local_map,longer_map,overlap,*,high=.61,low=.32,overlap_gate=.40):
        if not 0<low<high<=1 or not 0<overlap_gate<=1:
            raise ValueError("Invalid threshold")
        local,longer=_array(local),_array(longer)
        size=len(local)
        if not 0<size<=60000 or len(longer)!=size:
            raise ValueError("Window must be nonempty, aligned, at most 10 minutes")
        competing=np.asarray(overlap,float)
        if competing.shape!=(size,) or not np.isfinite(competing).all() or np.any((competing<0)|(competing>1)):
            raise ValueError("Invalid independent overlap mask")
        left,nl,al,il=_consensus(local,local_map,high,low)
        right,nr,ar,ir=_consensus(longer,longer_map,high,low)
        self.risk=(competing>=overlap_gate)|(nl>=2)|(nr>=2)
        self.disagree=(left>=0)&(right>=0)&(left!=right)
        self.support=np.where((left==right)&~self.risk,left,UNKNOWN).astype(np.int16)
        self.local_count=nl.astype(np.uint8)
        self.long_count=nr.astype(np.uint8)
        self._channels=((al,il),(ar,ir))

    def at(self,start_ms,end_ms,*,prior=UNKNOWN,veto=False):
        """Propose a voice only when both maps agree over a sufficient part of a word.

        The input is half-open. The full duration is charged against coverage,
        including out-of-window estimates. No uncovered tail is extrapolated.
        """
        if type(start_ms) is not int or type(end_ms) is not int or not MULTIPLE<=prior<=255:
            raise ValueError("Invalid boundaries or voice")
        a,b=start_ms//10,(end_ms+9)//10
        if end_ms<=start_ms or a<0 or b>len(self.support):
            return Result(UNKNOWN,"timing",0,0,max(0,b-a),())
        votes=self.support[a:b]
        total=len(votes)
        risk=int(self.risk[a:b].sum())
        conflict=int(self.disagree[a:b].sum())
        tags=set()
        for active,ids in self._channels:
            tags.update(int(k) for k in ids[active[a:b].any(axis=0)] if k>=0)
        if prior>=0:
            tags.add(prior)
        others=tuple(sorted(tags))
        counts=np.bincount(votes[votes>=0].astype(int),minlength=1)
        winner=int(counts.argmax())
        weight=int(counts[winner])
        def out(reason,label=UNKNOWN):
            return Result(label,reason,weight,risk,total,others)
        if prior==MULTIPLE or risk>=max(1,total*.1) or self.risk[(a+b-1)//2]:
            return out("overlap",MULTIPLE)
        if veto or conflict or (weight and prior>=0 and prior!=winner):
            return out("conflict")
        if risk or len(tags)>1 or counts.sum()!=weight:
            return out("boundary")
        if total<5 or total>170 or not weight:
            return out("weak")
        if prior==UNKNOWN:
            if weight<max(12,.82*total):
                return out("weak")
            return out("additional",winner)
        if weight<.62*total:
            return out("weak")
        return out("consistent",winner)
